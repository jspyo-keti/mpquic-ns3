/* -*- Mode:C++; c-file-style:"gnu"; indent-tabs-mode:nil; -*- */
/*
 * mpquic-sched-lab: MPQUIC scheduler experiment program for handover scenarios.
 *
 * Based on scratch/wns3-mpquic-two-path.cc (QUIC settings, OLIA, buffer sizes,
 * static routing idea). Differences: N paths built in loops, no cross-traffic
 * nodes, no 0.1 s random re-draw loop, systematic IP plan, run summary output.
 *
 * Topology (path k = 0..N-1, node ids: client 0, server 1, router A 2+2k, B 3+2k):
 *
 *            10.<k+1>.1.0/24     10.<k+1>.2.0/24      10.<k+1>.3.0/24
 *   client(0) ------------ A(2+2k) ============ B(3+2k) ------------ server(1)
 *        .1   100Mbps/0ms  .2    .1  profile   .2    .1  100Mbps/0ms  .2
 *
 * Client and server: path k = interface k+1 (interface 0 is loopback).
 * Server connect address: P0 address 10.1.3.2, port 9.
 *
 * Time base: server app starts at simulation 0 s, client app at --commStart
 * (= app time 0 s). maxSimTime, fct_s, last_rx_s, events.csv times are app times.
 * Exception: column 2 of scheduler<N>-rx.txt is simulation time (= app time + commStart).
 *
 * scheduler<N>-rx.txt column 6 (throughput) uses the same integer division as
 * wns3-mpquic-two-path.cc (rxBytes * 8 / 1024 / 1024 in integers, so truncated);
 * use the rxBytes column (3) for exact values. Format kept as week 1-2.
 * summary.csv p<k>_rx_bytes are FlowMonitor IP-level bytes (headers and
 * retransmissions included); path share = pK / sum of pK, not pK / rx_bytes.
 *
 * Files (scratch/mpquic-sched-lab/, built as one program by waf):
 *   mpquic-sched-lab.cc  arguments, setup order, run state, summary.csv (this file)
 *   topology.*           path profiles, N-path topology, flow -> path
 *   link-state.*         error models, ApplyLinkState, events.csv
 *   scenarios.*          handover scenarios (link events)
 *   timeseries.*         timeseries.csv (+ NetSimulyzer graphs / NetAnim counters)
 *   visual.*             NetSimulyzer and NetAnim (layout, links, ACK view, netsim-tx.csv)
 *   ratio-switch.*       FixedRatio target changes at given app times (--ratioAt)
 *   nslog.*              ns-3 log to ns-log.txt (--nsLog)
 *
 * Link state (ApplyLinkState): rate on the router A side device only (data
 * direction), channel Delay (both directions), random loss on the router B side
 * device receive error model (data direction, packet unit). A cut sets loss 1 on
 * both bottleneck devices (both directions).
 */

#include "lab-common.h"
#include "topology.h"
#include "link-state.h"
#include "scenarios.h"
#include "timeseries.h"
#include "visual.h"
#include "nslog.h"
#include "ratio-switch.h"

NS_LOG_COMPONENT_DEFINE ("MpquicSchedLab");

// ---- run state ----
static uint64_t g_dataSize = 0;
static uint64_t g_rxBytes = 0;
static double g_lastRxApp = -1.0;
static bool g_completed = false;
static double g_fctApp = 0.0;

static void
SinkRx (Ptr<const Packet> pkt, const Address &)
{
  g_rxBytes += pkt->GetSize ();
  g_lastRxApp = Simulator::Now ().GetSeconds () - g_commStart;
  if (g_dataSize > 0 && !g_completed && g_rxBytes >= g_dataSize)
    {
      g_completed = true;
      g_fctApp = g_lastRxApp;
      Simulator::Stop (Seconds (1.0));
    }
}

// Same 6 columns as wns3-mpquic-two-path.cc, for every data-direction flow, every 50 ms.
static void
ThroughputMonitor (FlowMonitorHelper *fmhelper, Ptr<FlowMonitor> flowMon,
                   Ptr<OutputStreamWrapper> stream, const std::vector<PathLinks> *paths)
{
  std::map<FlowId, FlowMonitor::FlowStats> flowStats = flowMon->GetFlowStats ();
  Ptr<Ipv4FlowClassifier> classing = DynamicCast<Ipv4FlowClassifier> (fmhelper->GetClassifier ());
  for (std::map<FlowId, FlowMonitor::FlowStats>::const_iterator s = flowStats.begin (); s != flowStats.end (); ++s)
    {
      if (DataFlowPath (classing->FindFlow (s->first), *paths) < 0)
        {
          continue;
        }
      double dur = s->second.timeLastRxPacket.GetSeconds () - s->second.timeFirstRxPacket.GetSeconds ();
      double thr = dur > 0 ? s->second.rxBytes * 8 / 1024 / 1024 / dur : 0.0;
      *stream->GetStream () << s->first << "\t" << Simulator::Now ().GetSeconds () << "\t"
                            << s->second.rxBytes << "\t" << s->second.rxPackets << "\t"
                            << s->second.lastDelay.GetMilliSeconds () << "\t" << thr << std::endl;
    }
  Simulator::Schedule (Seconds (0.05), &ThroughputMonitor, fmhelper, flowMon, stream, paths);
}

int
main (int argc, char *argv[])
{
  std::chrono::steady_clock::time_point wallStart = std::chrono::steady_clock::now ();

  std::string profile = "wifi5g";
  std::string scenario = "ho_fade";
  double hoStart = -1.0;          // -1 = scenario default (ho_long 5.0, others 2.0)
  double hoDur = -1.0;            // -1 = scenario default (2.0)
  int64_t dataSize = -1;          // -1 = profile/scenario default
  double maxSimTime = 60.0;
  double commStart = 1.0;
  int schedulerType = MpQuicScheduler::ROUND_ROBIN;
  std::string ratio = "50:50";       // FixedRatio (SchedulerType 7) target P0:P1
  std::string ratioMode = "strict";  // FixedRatio when the window of the target path is full
  std::string ratioAt = "";          // FixedRatio target changes, app time=ratio
  int seed = 1;
  int ccType = QuicSocketBase::OLIA;
  std::string outPrefix = ".";
  std::string animFile = "";      // empty = no NetAnim output
  double animStart = 0.0;         // app time (s)
  double animStop = 5.0;          // app time (s)
  std::string netsimFile = "";    // empty = no NetSimulyzer output
  double netsimInterval = 0.1;    // throughput graph interval (s)
  bool tsLog = true;              // time-series tracking -> timeseries.csv
  double tsInterval = 0.1;        // sampling interval (s)
  std::string nsLog = "warn";     // ns-3 log level saved to ns-log.txt
  bool animMeta = false;          // NetAnim packet metadata (headers as text)

  // BLEST/ECF attributes: defaults as the week 1-2 sweeps passed them
  // (1w-2w/scenarios.json BLambda=200, BVar=0). MabRate/Select as wns3-mpquic-two-path.cc.
  int bVar = 0;
  int bLambda = 200;
  int mrate = 52428800;
  int mselect = 3;

  CommandLine cmd;
  cmd.AddValue ("profile", "link profile: wifi5g | drone", profile);
  cmd.AddValue ("scenario", "scenario: none | ho_fade | ho_blackout | ho_mbb_emul | ho_long", scenario);
  cmd.AddValue ("hoStart", "first event app time (s); -1 = per scenario (ho_long 5.0, others 2.0)", hoStart);
  cmd.AddValue ("hoDur", "handover duration (s); -1 = per scenario (2.0)", hoDur);
  cmd.AddValue ("dataSize", "bytes to send, 0 = unlimited, -1 = profile/scenario default", dataSize);
  cmd.AddValue ("maxSimTime", "app-time limit (s)", maxSimTime);
  cmd.AddValue ("commStart", "client app start, simulation time (s) = app time 0", commStart);
  cmd.AddValue ("SchedulerType", "scheduler type (0 - ROUND_ROBIN, 1 - MIN_RTT, 2 - BLEST, 3 - ECF, 4 - Peekaboo, 5 - EAT, 6 - MinRTT-multi, 7 - FixedRatio)", schedulerType);
  cmd.AddValue ("ratio", "SchedulerType 7: target share of new data per path, e.g. 70:30", ratio);
  cmd.AddValue ("ratioMode", "SchedulerType 7, target path window full: strict (wait) | spill (use another path; "
                "with a bulk backlog this fills every window, so the ratio has no effect)", ratioMode);
  cmd.AddValue ("ratioAt", "SchedulerType 7: target changes at app times, e.g. 2.0=0:100,4.0=70:30", ratioAt);
  cmd.AddValue ("Seed", "RNG seed", seed);
  cmd.AddValue ("CcType", "congestion control type (0 - QuicNewReno, 1 - OLIA)", ccType);
  cmd.AddValue ("BLambda", "BLEST lambda (ns3::MpQuicScheduler::BlestLambda)", bLambda);
  cmd.AddValue ("BVar", "BLEST/ECF var (ns3::MpQuicScheduler::BlestVar)", bVar);
  cmd.AddValue ("outPrefix", "output directory", outPrefix);
  cmd.AddValue ("anim", "NetAnim XML file; empty = off", animFile);
  cmd.AddValue ("animStart", "NetAnim start, app time (s)", animStart);
  cmd.AddValue ("animStop", "NetAnim stop, app time (s)", animStop);
  cmd.AddValue ("tsLog", "write timeseries.csv (per-path cwnd, in-flight, RTT, retx, drops, TLP/RTO, ...)", tsLog);
  cmd.AddValue ("tsInterval", "timeseries.csv sampling interval (s)", tsInterval);
  cmd.AddValue ("nsLog", "ns-3 log to <outPrefix>/ns-log.txt: off | warn | quic-info | info", nsLog);
  cmd.AddValue ("animMeta", "NetAnim: include packet headers (QUIC PathID, frame types); large file", animMeta);
  cmd.AddValue ("netsim", "NetSimulyzer JSON file; empty = off", netsimFile);
  cmd.AddValue ("netsimInterval", "NetSimulyzer throughput interval (s)", netsimInterval);
  cmd.Parse (argc, argv);

  std::vector<PathSpec> spec = MakeProfile (profile);
  if ((hoStart < 0 && hoStart != -1.0) || (hoDur < 0 && hoDur != -1.0))
    {
      NS_FATAL_ERROR ("--hoStart and --hoDur must be >= 0, or -1 for the scenario default");
    }
  if (hoStart == -1.0)
    {
      hoStart = (scenario == "ho_long") ? 5.0 : 2.0;
    }
  if (hoDur == -1.0)
    {
      hoDur = 2.0;
    }
  if (scenario == "ho_long" && hoDur >= 10)
    {
      NS_FATAL_ERROR ("ho_long: --hoDur must be < 10 (P0 recover at hoStart+10+hoDur would be at "
                      "or after the P1 shield / P0 return at hoStart+20)");
    }
  if (dataSize < -1)
    {
      NS_FATAL_ERROR ("--dataSize must be >= 0, or -1 for the profile default");
    }
  if (dataSize == -1)
    {
      if (scenario == "ho_long")
        {
          dataSize = (profile == "wifi5g") ? 75000000 : 60000000;
        }
      else
        {
          dataSize = (profile == "wifi5g") ? 25000000 : 20000000;
        }
    }
  if (maxSimTime <= 0 || commStart < 0)
    {
      NS_FATAL_ERROR ("--maxSimTime must be > 0 and --commStart >= 0");
    }
  if (!animFile.empty () && (animStart < 0 || animStop <= animStart))
    {
      NS_FATAL_ERROR ("--animStart must be >= 0 and --animStop > --animStart");
    }
  if (tsLog && tsInterval <= 0)
    {
      NS_FATAL_ERROR ("--tsInterval must be > 0");
    }
  if (!netsimFile.empty () && netsimInterval <= 0)
    {
      NS_FATAL_ERROR ("--netsimInterval must be > 0");
    }
  if (ratioMode != "spill" && ratioMode != "strict")
    {
      NS_FATAL_ERROR ("Unknown --ratioMode '" << ratioMode << "' (expected spill | strict)");
    }
  if (std::count (ratio.begin (), ratio.end (), ':') + 1 != static_cast<long> (spec.size ()))
    {
      NS_FATAL_ERROR ("--ratio '" << ratio << "': expected " << spec.size () << " values, e.g. 70:30");
    }
  if (!ratioAt.empty () && schedulerType != MpQuicScheduler::FIXED_RATIO)
    {
      NS_FATAL_ERROR ("--ratioAt needs --SchedulerType=7");
    }
  std::vector<RatioChange> ratioChanges = ParseRatioAt (ratioAt, spec.size ());
  g_commStart = commStart;
  g_maxSimTime = maxSimTime;
  g_dataSize = static_cast<uint64_t> (dataSize);

  // ns-3 log from here on (setup included) to <outPrefix>/ns-log.txt.
  if (outPrefix != ".")
    {
      SystemPath::MakeDirectories (outPrefix);   // "." exists; MakeDirectories would log an error for it
    }
  NsLogStart (outPrefix, nsLog);

  Time::SetResolution (Time::NS);
  RngSeedManager::SetSeed (seed);

  TypeId ccTypeId = MpQuicCongestionOps::GetTypeId ();
  if (ccType == QuicSocketBase::OLIA)
    {
      ccTypeId = MpQuicCongestionOps::GetTypeId ();
    }
  if (ccType == QuicSocketBase::QuicNewReno)
    {
      ccTypeId = QuicCongestionOps::GetTypeId ();
    }

  Config::SetDefault ("ns3::QuicSocketBase::SocketSndBufSize", UintegerValue (40000000));
  Config::SetDefault ("ns3::QuicStreamBase::StreamSndBufSize", UintegerValue (40000000));
  Config::SetDefault ("ns3::QuicSocketBase::SocketRcvBufSize", UintegerValue (40000000));
  Config::SetDefault ("ns3::QuicStreamBase::StreamRcvBufSize", UintegerValue (40000000));

  Config::SetDefault ("ns3::QuicSocketBase::EnableMultipath", BooleanValue (true));
  Config::SetDefault ("ns3::QuicSocketBase::CcType", IntegerValue (ccType));
  Config::SetDefault ("ns3::QuicL4Protocol::SocketType", TypeIdValue (ccTypeId));
  Config::SetDefault ("ns3::MpQuicScheduler::SchedulerType", IntegerValue (schedulerType));
  Config::SetDefault ("ns3::MpQuicScheduler::TargetRatio", StringValue (ratio));
  Config::SetDefault ("ns3::MpQuicScheduler::RatioStrict", BooleanValue (ratioMode == "strict"));
  Config::SetDefault ("ns3::MpQuicScheduler::BlestVar", UintegerValue (bVar));
  Config::SetDefault ("ns3::MpQuicScheduler::BlestLambda", UintegerValue (bLambda));
  Config::SetDefault ("ns3::MpQuicScheduler::MabRate", UintegerValue (mrate));
  Config::SetDefault ("ns3::MpQuicScheduler::Select", UintegerValue (mselect));

  // Node 0 = client, node 1 = server; routers get 2+2k, 3+2k in BuildTopology.
  NodeContainer ends;
  ends.Create (2);
  Ptr<Node> cli = ends.Get (0);
  Ptr<Node> srv = ends.Get (1);
  QuicHelper stack;
  stack.InstallQuic (cli);
  stack.InstallQuic (srv);

  // Initial link state per path (random draw only for a < b ranges). Both bottleneck
  // devices are installed with the initial rate; events change only router A side.
  std::vector<LinkState> init;
  std::vector<PathSpec> installed = spec;
  for (uint32_t k = 0; k < spec.size (); ++k)
    {
      init.push_back (InitialLinkState (k, spec[k]));
      installed[k].rateA = installed[k].rateB = init[k].rateMbps;
      installed[k].delayA = installed[k].delayB = init[k].delayMs;
    }

  std::vector<PathLinks> paths = BuildTopology (cli, srv, installed);
  CheckInterfaceOrder (cli, paths, true);
  CheckInterfaceOrder (srv, paths, false);

  g_events.open ((outPrefix + "/events.csv").c_str ());
  g_events << std::setprecision (9);
  g_events << "t_app_s,path,label,rate_mbps,delay_ms,loss,cut" << std::endl;
  InstallErrorModels (paths);

  // NetSimulyzer: orchestrator and event log are created before the "init" rows so
  // the initial link states appear in the log too. Writes the JSON on Simulator::Destroy.
  Ptr<netsimulyzer::Orchestrator> nsOrch = NetsimCreate (netsimFile);
  // Devices stay installed with the normal state (ACK direction keeps it); only the
  // applied initial state differs: ho_mbb_emul starts P1 in the weak 5G state.
  g_normal = init;
  std::vector<LinkState> start = init;
  if (scenario == "ho_mbb_emul")
    {
      start[1] = MbbP1Weak (init[1]);
    }
  for (uint32_t k = 0; k < paths.size (); ++k)
    {
      ApplyLinkState (k, start[k], "init");
    }
  ScheduleScenario (scenario, profile, hoStart, hoDur);

  double stopTime = commStart + maxSimTime;
  uint16_t port = 9;

  MpquicBulkSendHelper source ("ns3::QuicSocketFactory", InetSocketAddress (paths[0].srvAddr, port));
  source.SetAttribute ("MaxBytes", UintegerValue (g_dataSize));
  ApplicationContainer sourceApps = source.Install (cli);
  sourceApps.Start (Seconds (commStart));
  sourceApps.Stop (Seconds (stopTime));

  ScheduleRatioChanges (ratioChanges, commStart, sourceApps.Get (0));

  PacketSinkHelper sink ("ns3::QuicSocketFactory", InetSocketAddress (Ipv4Address::GetAny (), port));
  ApplicationContainer sinkApps = sink.Install (srv);
  sinkApps.Start (Seconds (0.0));
  sinkApps.Stop (Seconds (stopTime));
  sinkApps.Get (0)->TraceConnectWithoutContext ("Rx", MakeCallback (&SinkRx));

  std::ostringstream base;
  base << outPrefix << "/scheduler" << schedulerType;

  AsciiTraceHelper asciiTraceHelper;
  Ptr<OutputStreamWrapper> stream = asciiTraceHelper.CreateFileStream (base.str () + "-rx.txt");

  FlowMonitorHelper flowmon;
  Ptr<FlowMonitor> monitor = flowmon.InstallAll ();
  ThroughputMonitor (&flowmon, monitor, stream, &paths);

  // Fixed positions (constant-position mobility, no randomness). NetAnim reads them when
  // its writer is created, NetSimulyzer at simulation start, so NetAnim gets its layout
  // first and NetSimulyzer the mirrored one after the NetAnim writer exists.
  if (!animFile.empty () || !netsimFile.empty ())
    {
      SetLayout (cli, srv, paths, LAYOUT_NETANIM);
    }

  // NetSimulyzer (only with --netsim).
  if (nsOrch)
    {
      NetsimSetup (nsOrch, cli, srv, paths, sinkApps.Get (0), netsimInterval, stopTime, outPrefix);
    }

  // NetAnim (only with --anim): window in app time.
  AnimationInterface *anim = 0;
  if (!animFile.empty ())
    {
      anim = NetAnimSetup (animFile, animMeta, commStart + animStart, commStart + animStop, cli, srv, paths);
      // Positions are fixed: stop NetAnim's mobility polling so the NetSimulyzer layout
      // below never reaches the NetAnim file.
      anim->SetMobilityPollInterval (Seconds (stopTime + 1));
    }
  if (nsOrch)
    {
      SetLayout (cli, srv, paths, LAYOUT_NETSIM);
    }

  // Time-series tracking (default on; after NetAnim and NetSimulyzer setup, before Run).
  if (tsLog)
    {
      TimeseriesSetup (outPrefix, tsInterval, commStart, stopTime, sourceApps.Get (0), &flowmon, monitor, &paths,
                       cli, srv, &g_rxBytes, nsOrch, anim);
    }

  Simulator::Stop (Seconds (stopTime));
  Simulator::Run ();
  double simEnd = Simulator::Now ().GetSeconds ();

  // Per-path server-side bytes from data-direction flows.
  monitor->CheckForLostPackets ();
  Ptr<Ipv4FlowClassifier> classifier = DynamicCast<Ipv4FlowClassifier> (flowmon.GetClassifier ());
  FlowMonitor::FlowStatsContainer stats = monitor->GetFlowStats ();
  std::vector<uint64_t> pathRx (paths.size (), 0);
  std::ofstream pathsFile ((base.str () + "-paths.txt").c_str ());
  pathsFile << "path flowId" << std::endl;
  for (FlowMonitor::FlowStatsContainer::const_iterator i = stats.begin (); i != stats.end (); ++i)
    {
      int k = DataFlowPath (classifier->FindFlow (i->first), paths);
      if (k < 0 || k >= static_cast<int> (paths.size ()))
        {
          continue;
        }
      pathRx[k] += i->second.rxBytes;
      pathsFile << k << " " << i->first << std::endl;
    }
  pathsFile.close ();

  Simulator::Destroy ();
  TimeseriesClose ();
  VisualCleanup ();
  NsLogStop ();
  delete anim;
  g_events.close ();
  double simWall = std::chrono::duration<double> (std::chrono::steady_clock::now () - wallStart).count ();

  double avgThr = g_completed ? g_dataSize * 8.0 / g_fctApp / 1e6
                              : g_rxBytes * 8.0 / maxSimTime / 1e6;

  std::ofstream sum ((outPrefix + "/summary.csv").c_str ());
  sum << std::setprecision (9);
  sum << "profile,scenario,scheduler_id,seed,ho_start_s,ho_dur_s,data_size,max_sim_time_s,comm_start_s,"
         "completed,fct_s,rx_bytes,last_rx_s,avg_thr_mbps";
  for (uint32_t k = 0; k < paths.size (); ++k)
    {
      sum << ",p" << k << "_rx_bytes";
    }
  sum << ",sim_wall_s,p95_pkt_delay_ms,p99_pkt_delay_ms" << std::endl;
  sum << profile << "," << scenario << "," << schedulerType << "," << seed << ","
      << hoStart << "," << hoDur << "," << g_dataSize << "," << maxSimTime << "," << commStart << ","
      << (g_completed ? 1 : 0) << ",";
  if (g_completed)
    {
      sum << g_fctApp;
    }
  sum << "," << g_rxBytes << ",";
  if (g_lastRxApp >= 0)
    {
      sum << g_lastRxApp;
    }
  sum << "," << avgThr;
  for (uint32_t k = 0; k < paths.size (); ++k)
    {
      sum << "," << pathRx[k];
    }
  sum << "," << simWall;
  for (double pct : {95.0, 99.0})
    {
      double ms = TimeseriesDelayPct (pct);   // < 0: no data packet measured (or --tsLog=0)
      sum << ",";
      if (ms >= 0)
        {
          sum << ms;
        }
    }
  sum << std::endl;
  sum.close ();

  std::cout << "mpquic-sched-lab: profile=" << profile << " scenario=" << scenario
            << " scheduler=" << schedulerType << " seed=" << seed
            << " completed=" << (g_completed ? 1 : 0) << " rx_bytes=" << g_rxBytes
            << " sim_end_app_s=" << simEnd - commStart << std::endl;
  return 0;
}
