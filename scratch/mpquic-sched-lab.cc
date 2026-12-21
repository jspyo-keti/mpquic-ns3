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
 * Link state (ApplyLinkState): rate on the router A side device only (data
 * direction), channel Delay (both directions), random loss on the router B side
 * device receive error model (data direction, packet unit). A cut sets loss 1 on
 * both bottleneck devices (both directions).
 */

#include "ns3/core-module.h"
#include "ns3/network-module.h"
#include "ns3/internet-module.h"
#include "ns3/quic-module.h"
#include "ns3/point-to-point-module.h"
#include "ns3/applications-module.h"
#include "ns3/flow-monitor-module.h"
#include "ns3/netanim-module.h"
#include "ns3/netsimulyzer-module.h"
// mpquic-bulk-send-application.h reuses bulk-send's include guard
#undef BULK_SEND_APPLICATION_H
#include "ns3/mpquic-bulk-send-application.h"
#include <chrono>
#include <algorithm>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <memory>
#include <sstream>
#include <string>
#include <vector>

using namespace ns3;

NS_LOG_COMPONENT_DEFINE ("MpquicSchedLab");

// Link profile of one path (bottleneck A-B). Rates in Mbps, one-way delay in ms,
// loss as packet loss rate. Range [a, b]; profile defaults use a = b (fixed).
struct PathSpec
{
  double rateA, rateB, delayA, delayB, loss;
};

// Devices and endpoint addresses of one path.
// neck.Get (0) = router A side, neck.Get (1) = router B side.
struct PathLinks
{
  Ptr<Node> ra, rb;
  NetDeviceContainer acc0, neck, acc1;
  Ipv4Address cliAddr, srvAddr;
};

std::vector<PathSpec>
MakeProfile (const std::string &profile)
{
  std::vector<PathSpec> spec;
  if (profile == "wifi5g")
    {
      spec.push_back ({25, 25, 5, 5, 0.0005});   // P0 Wi-Fi
      spec.push_back ({15, 15, 20, 20, 0.001});  // P1 5G
    }
  else if (profile == "drone")
    {
      spec.push_back ({20, 20, 6, 6, 0.0005});   // P0 indoor Wi-Fi / mesh
      spec.push_back ({12, 12, 25, 25, 0.002});  // P1 outdoor 5G / relay
    }
  else
    {
      NS_FATAL_ERROR ("Unknown --profile '" << profile << "' (expected wifi5g | drone)");
    }
  return spec;
}

static Ipv4Address
PathSubnet (uint32_t k, uint32_t segment)
{
  std::ostringstream os;
  os << "10." << (k + 1) << "." << segment << ".0";
  return Ipv4Address (os.str ().c_str ());
}

// Builds N paths in a loop. Client/server must already have their QUIC stack.
// Routers are created here (node ids 2+2k, 3+2k when cli=0, srv=1 were created first).
std::vector<PathLinks>
BuildTopology (Ptr<Node> cli, Ptr<Node> srv, const std::vector<PathSpec> &spec)
{
  std::vector<PathLinks> paths;
  InternetStackHelper internet;
  Ipv4AddressHelper ipv4;
  PointToPointHelper access;
  access.SetDeviceAttribute ("DataRate", StringValue ("100Mbps"));
  access.SetChannelAttribute ("Delay", StringValue ("0ms"));

  for (uint32_t k = 0; k < spec.size (); ++k)
    {
      PathLinks p;
      p.ra = CreateObject<Node> ();
      p.rb = CreateObject<Node> ();
      internet.Install (p.ra);
      internet.Install (p.rb);

      // Install and address in path order so that path k = interface k+1 on
      // the client and on the server.
      p.acc0 = access.Install (cli, p.ra);
      PointToPointHelper neck;
      neck.SetDeviceAttribute ("DataRate", DataRateValue (DataRate (static_cast<uint64_t> (spec[k].rateA * 1e6))));
      neck.SetChannelAttribute ("Delay", TimeValue (Time::FromDouble (spec[k].delayA, Time::MS)));
      p.neck = neck.Install (p.ra, p.rb);
      p.acc1 = access.Install (p.rb, srv);

      ipv4.SetBase (PathSubnet (k, 1), "255.255.255.0");
      Ipv4InterfaceContainer i1 = ipv4.Assign (p.acc0);
      ipv4.SetBase (PathSubnet (k, 2), "255.255.255.0");
      ipv4.Assign (p.neck);
      ipv4.SetBase (PathSubnet (k, 3), "255.255.255.0");
      Ipv4InterfaceContainer i3 = ipv4.Assign (p.acc1);

      p.cliAddr = i1.GetAddress (0);   // 10.<k+1>.1.1
      p.srvAddr = i3.GetAddress (1);   // 10.<k+1>.3.2
      paths.push_back (p);
    }

  // Static host routes on the endpoints; routers use global routing.
  Ipv4StaticRoutingHelper staticHelper;
  Ptr<Ipv4StaticRouting> cliRt = staticHelper.GetStaticRouting (cli->GetObject<Ipv4> ());
  Ptr<Ipv4StaticRouting> srvRt = staticHelper.GetStaticRouting (srv->GetObject<Ipv4> ());
  for (uint32_t k = 0; k < paths.size (); ++k)
    {
      std::ostringstream raAddr, rbAddr;
      raAddr << "10." << (k + 1) << ".1.2";
      rbAddr << "10." << (k + 1) << ".3.1";
      cliRt->AddHostRouteTo (paths[k].srvAddr, Ipv4Address (raAddr.str ().c_str ()), k + 1);
      srvRt->AddHostRouteTo (paths[k].cliAddr, Ipv4Address (rbAddr.str ().c_str ()), k + 1);
    }
  Ipv4GlobalRoutingHelper::PopulateRoutingTables ();
  return paths;
}

// QUIC multipath maps path k to interface k+1; abort if the order is wrong.
void
CheckInterfaceOrder (Ptr<Node> n, const std::vector<PathLinks> &paths, bool client)
{
  Ptr<Ipv4> ip = n->GetObject<Ipv4> ();
  if (ip->GetNInterfaces () != paths.size () + 1)
    {
      NS_FATAL_ERROR ("Node " << n->GetId () << " has " << ip->GetNInterfaces ()
                      << " interfaces, expected " << paths.size () + 1);
    }
  for (uint32_t k = 0; k < paths.size (); ++k)
    {
      Ipv4Address want = client ? paths[k].cliAddr : paths[k].srvAddr;
      Ipv4Address got = ip->GetAddress (k + 1, 0).GetLocal ();
      if (got != want)
        {
          NS_FATAL_ERROR ((client ? "Client" : "Server") << " interface " << k + 1
                          << " has " << got << ", expected path " << k << " address " << want);
        }
    }
}


// ---- link state engine ----
// Bottleneck state of one path. rate in Mbps, one-way delay in ms, loss as packet
// loss rate (data direction). cut = both directions dropped (loss 1 on both devices).
struct LinkState
{
  double rateMbps;
  double delayMs;
  double loss;
  bool cut;
};

static double g_commStart = 1.0;
static std::vector<PathLinks> g_paths;
static std::vector<Ptr<RateErrorModel> > g_dataEm;  // router B side device (data direction)
static std::vector<Ptr<RateErrorModel> > g_cutEm;   // router A side device (cut only)
static std::ofstream g_events;
// NetSimulyzer event log (only with --netsim); null otherwise.
static Ptr<netsimulyzer::LogStream> g_nsLog;
// NetSimulyzer 3D view (only with --netsim): one logical link per bottleneck (gray while
// cut) and throttled transmission bubbles at the routers.
static std::vector<Ptr<netsimulyzer::LogicalLink> > g_nsLinks;
static std::vector<netsimulyzer::Color3> g_nsPathColor;
static std::vector<bool> g_pathCut;      // current cut state per path (NetSimulyzer bubbles)

// Random stream numbers of path k: data loss 1000+10k, rate 1000+10k+1,
// delay 1000+10k+2, cut model 1000+10k+3 (its draws never change the outcome).
static int64_t
PathStream (uint32_t k, uint32_t offset)
{
  return 1000 + 10 * static_cast<int64_t> (k) + offset;
}

static Ptr<RateErrorModel>
MakePacketErrorModel (int64_t stream)
{
  Ptr<UniformRandomVariable> uv = CreateObject<UniformRandomVariable> ();
  uv->SetStream (stream);
  Ptr<RateErrorModel> em = CreateObject<RateErrorModel> ();
  em->SetAttribute ("RanVar", PointerValue (uv));
  em->SetAttribute ("ErrorUnit", EnumValue (RateErrorModel::ERROR_UNIT_PACKET));
  em->SetAttribute ("ErrorRate", DoubleValue (0.0));
  return em;
}

// Creates the two error models of every path once and attaches them; events only
// change ErrorRate afterwards.
static void
InstallErrorModels (const std::vector<PathLinks> &paths)
{
  g_paths = paths;
  for (uint32_t k = 0; k < paths.size (); ++k)
    {
      Ptr<RateErrorModel> data = MakePacketErrorModel (PathStream (k, 0));
      Ptr<RateErrorModel> cut = MakePacketErrorModel (PathStream (k, 3));
      paths[k].neck.Get (1)->SetAttribute ("ReceiveErrorModel", PointerValue (data));
      paths[k].neck.Get (0)->SetAttribute ("ReceiveErrorModel", PointerValue (cut));
      g_dataEm.push_back (data);
      g_cutEm.push_back (cut);
    }
}

// Initial state of path k: value in [a, b]; random draw only when a < b.
static LinkState
InitialLinkState (uint32_t k, const PathSpec &p)
{
  LinkState s = {p.rateA, p.delayA, p.loss, false};
  if (p.rateA < p.rateB)
    {
      Ptr<UniformRandomVariable> rv = CreateObject<UniformRandomVariable> ();
      rv->SetStream (PathStream (k, 1));
      s.rateMbps = rv->GetValue (p.rateA, p.rateB);
    }
  if (p.delayA < p.delayB)
    {
      Ptr<UniformRandomVariable> rv = CreateObject<UniformRandomVariable> ();
      rv->SetStream (PathStream (k, 2));
      s.delayMs = rv->GetValue (p.delayA, p.delayB);
    }
  return s;
}

void
ApplyLinkState (uint32_t k, const LinkState &s, const std::string &label)
{
  if (k >= g_paths.size ())
    {
      NS_FATAL_ERROR ("ApplyLinkState: no path " << k);
    }
  if (s.rateMbps <= 0 || s.delayMs < 0 || s.loss < 0 || s.loss > 1)
    {
      NS_FATAL_ERROR ("ApplyLinkState: bad state for path " << k << " (" << label << ")");
    }
  const PathLinks &p = g_paths[k];
  Ptr<PointToPointNetDevice> devA = DynamicCast<PointToPointNetDevice> (p.neck.Get (0));
  devA->SetDataRate (DataRate (static_cast<uint64_t> (s.rateMbps * 1e6)));
  devA->GetChannel ()->SetAttribute ("Delay", TimeValue (Time::FromDouble (s.delayMs, Time::MS)));
  g_dataEm[k]->SetAttribute ("ErrorRate", DoubleValue (s.cut ? 1.0 : s.loss));
  g_cutEm[k]->SetAttribute ("ErrorRate", DoubleValue (s.cut ? 1.0 : 0.0));

  // The initial state is applied before the client starts; it is logged at app time 0.
  double tApp = std::max (0.0, Simulator::Now ().GetSeconds () - g_commStart);
  g_events << tApp << "," << k << "," << label << "," << s.rateMbps << "," << s.delayMs
           << "," << s.loss << "," << (s.cut ? 1 : 0) << std::endl;
  if (k < g_pathCut.size ())
    {
      g_pathCut[k] = s.cut;
    }
  if (k < g_nsLinks.size ())
    {
      g_nsLinks[k]->SetColor (s.cut ? netsimulyzer::GRAY_50 : g_nsPathColor[k]);
    }
  if (g_nsLog)
    {
      std::ostringstream m;
      m << "t_app=" << tApp << " s  P" << k << " " << label << ": " << s.rateMbps << " Mbps, "
        << s.delayMs << " ms, loss " << s.loss << (s.cut ? ", CUT" : "") << "\n";
      g_nsLog->Write (m.str ());
    }
}

// NetSimulyzer throughput hooks (only with --netsim).
void
NsDevRx (Ptr<netsimulyzer::ThroughputSink> sink, Ptr<const Packet> p)
{
  sink->AddPacketSize (p->GetSize ());
}

void
NsAppRx (Ptr<netsimulyzer::ThroughputSink> sink, Ptr<const Packet> p, const Address &)
{
  sink->AddPacketSize (p->GetSize ());
}

// Transmission bubbles (only with --netsim): at most one per interval per router device,
// data direction at router A (path color), ACK direction at router B (gray, smaller).
struct NsTxBubble
{
  uint32_t path;
  Ptr<netsimulyzer::NodeConfiguration> node;
  netsimulyzer::Color3 color;
  double size;
  double interval;
  double last = -1;
};

void
NsTx (std::shared_ptr<NsTxBubble> b, Ptr<const Packet>)
{
  double now = Simulator::Now ().GetSeconds ();
  // While the path is cut every transmission is drawn (black): these few packets
  // (TLP probes) are lost and would otherwise be hidden by the sampling.
  bool cut = b->path < g_pathCut.size () && g_pathCut[b->path];
  if (!cut && b->last >= 0 && now - b->last < b->interval)
    {
      return;
    }
  b->last = now;
  b->node->Transmit (Seconds (b->interval), b->size, cut ? netsimulyzer::BLACK : b->color);
}

// NetSimulyzer ACK view (only with --netsim). QUIC packets are larger than the 1500 B MTU
// and are IP-fragmented, so frames are counted on the receiving host after reassembly
// (Ipv4L3Protocol "LocalDeliver", packet starts at the UDP header). The incoming
// interface gives the link: interface k+1 = path k (CheckInterfaceOrder). Packets are
// copied and decoded read-only: UDP / QUIC short header / frames, the same frame walk as
// QuicL5Protocol::DisgregateRecv. Long-header (handshake) packets are skipped.
struct NsAckView
{
  double interval = 0.1;
  double stop = 0;
  // srvAck[link][path]: MP_ACK frames for path `path` that arrived at the client
  // over link `link` (server-to-client direction).
  std::vector<std::vector<uint32_t> > srvAck;
  std::vector<uint32_t> srvAckOnly;      // ACK-only packets per link (server to client)
  std::vector<uint32_t> cliAck;          // MP_ACK frames per link arriving at the server
  std::vector<std::vector<Ptr<netsimulyzer::XYSeries> > > srvAckSeries;
  std::vector<Ptr<netsimulyzer::XYSeries> > srvAckOnlySeries;
  std::vector<Ptr<netsimulyzer::XYSeries> > cliAckSeries;
  std::vector<std::vector<bool> > crossLogged;
};
static NsAckView g_ack;

// Returns false if the packet is not a QUIC short-header packet.
static bool
DecodeQuicAcks (const Ipv4Header &ip, Ptr<const Packet> p, std::vector<uint8_t> &mpAckPaths, bool &onlyAck)
{
  if (ip.GetProtocol () != UdpL4Protocol::PROT_NUMBER || p->GetSize () < 9)
    {
      return false;
    }
  Ptr<Packet> c = p->Copy ();
  UdpHeader udp;
  c->RemoveHeader (udp);
  QuicHeader qh;
  c->RemoveHeader (qh);
  if (!qh.IsShort ())
    {
      return false;
    }
  onlyAck = true;
  while (c->GetSize () > 0)
    {
      QuicSubheader sub;
      if (c->RemoveHeader (sub) == 0)
        {
          break;
        }
      if (sub.IsMpAck ())
        {
          mpAckPaths.push_back (sub.GetPathId ());
        }
      else if (!sub.IsAck ())
        {
          onlyAck = false;
        }
      uint64_t len = sub.GetLength ();
      if (len > c->GetSize ())
        {
          break;
        }
      c->RemoveAtStart (len);
    }
  return true;
}

void
NsAckSrvRx (const Ipv4Header &ip, Ptr<const Packet> p, uint32_t iif)
{
  if (iif == 0 || iif > g_ack.srvAck.size ())
    {
      return;
    }
  uint32_t link = iif - 1;
  std::vector<uint8_t> paths;
  bool onlyAck = false;
  if (!DecodeQuicAcks (ip, p, paths, onlyAck))
    {
      return;
    }
  for (uint8_t j : paths)
    {
      if (j >= g_ack.srvAck[link].size ())
        {
          continue;
        }
      g_ack.srvAck[link][j]++;
      if (j != link && !g_ack.crossLogged[link][j] && g_nsLog)
        {
          g_ack.crossLogged[link][j] = true;
          std::ostringstream m;
          m << "t_app=" << Simulator::Now ().GetSeconds () - g_commStart << " s  first MP_ACK of P"
            << unsigned (j) << " seen on link P" << link << " (server to client)\n";
          g_nsLog->Write (m.str ());
        }
    }
  if (onlyAck && !paths.empty ())
    {
      g_ack.srvAckOnly[link]++;
    }
}

void
NsAckCliRx (const Ipv4Header &ip, Ptr<const Packet> p, uint32_t iif)
{
  if (iif == 0 || iif > g_ack.cliAck.size ())
    {
      return;
    }
  std::vector<uint8_t> paths;
  bool onlyAck = false;
  if (DecodeQuicAcks (ip, p, paths, onlyAck))
    {
      g_ack.cliAck[iif - 1] += paths.size ();
    }
}

// Appends one point per series (frames or packets per second) and resets the counters.
void
NsAckFlush ()
{
  double t = Simulator::Now ().GetSeconds ();
  for (uint32_t k = 0; k < g_ack.srvAck.size (); ++k)
    {
      for (uint32_t j = 0; j < g_ack.srvAck[k].size (); ++j)
        {
          g_ack.srvAckSeries[k][j]->Append (t, g_ack.srvAck[k][j] / g_ack.interval);
          g_ack.srvAck[k][j] = 0;
        }
      g_ack.srvAckOnlySeries[k]->Append (t, g_ack.srvAckOnly[k] / g_ack.interval);
      g_ack.cliAckSeries[k]->Append (t, g_ack.cliAck[k] / g_ack.interval);
      g_ack.srvAckOnly[k] = 0;
      g_ack.cliAck[k] = 0;
    }
  if (t + g_ack.interval <= g_ack.stop + 1e-9)
    {
      Simulator::Schedule (Seconds (g_ack.interval), &NsAckFlush);
    }
}

static Ptr<netsimulyzer::XYSeries>
NsMakeSeries (Ptr<netsimulyzer::Orchestrator> orch, const std::string &name,
              const netsimulyzer::Color3Value &color)
{
  Ptr<netsimulyzer::XYSeries> s = CreateObject<netsimulyzer::XYSeries> (orch);
  s->SetAttribute ("Name", StringValue (name));
  s->SetAttribute ("Legend", StringValue (name));
  s->SetAttribute ("Color", color);
  PointerValue x, y;
  s->GetAttribute ("XAxis", x);
  s->GetAttribute ("YAxis", y);
  x.Get<netsimulyzer::ValueAxis> ()->SetAttribute ("Name", StringValue ("Simulation time (s)"));
  y.Get<netsimulyzer::ValueAxis> ()->SetAttribute ("Name", StringValue ("per second"));
  return s;
}

// Schedules ApplyLinkState at simulation time commStart + tApp.
void
ScheduleLinkState (double tApp, uint32_t k, LinkState s, std::string label)
{
  Time at = Seconds (g_commStart + tApp);
  if (tApp < 0 || at < Simulator::Now ())
    {
      NS_FATAL_ERROR ("ScheduleLinkState: app time " << tApp << " is in the past");
    }
  Simulator::Schedule (at - Simulator::Now (), &ApplyLinkState, k, s, label);
}

// ---- scenarios (design 4.1-4.4) ----
static std::vector<LinkState> g_normal;   // initial (normal) state of every path
static double g_maxSimTime = 60.0;

struct ScenarioEvent
{
  double tApp;
  uint32_t k;
  LinkState s;
  std::string label;
};

// ho_fade P0 stage i = 0..3 (design 4.1). Stage 2 is also the ho_long P0
// degradation, stage 3 the ho_mbb_emul P0 degradation.
static LinkState
FadeStage (const std::string &profile, uint32_t i)
{
  static const LinkState wifi5g[4] = {
                                        {18, 15, 0.005, false},
                                        {10, 35, 0.02, false},
                                        {4, 70, 0.05, false},
                                        {1, 120, 0.12, false}
                                    };
  static const LinkState drone[4] = {
                                      {14, 20, 0.01, false},
                                      {7, 45, 0.03, false},
                                      {2, 80, 0.08, false},
                                      {0.5, 120, 0.15, false}
                                    };
  return (profile == "wifi5g") ? wifi5g[i] : drone[i];
}

// ho_mbb_emul P1 before hoStart (design 4.3): weak 5G, 1 Mbps / 100 ms, normal loss.
// It is P1's initial state in that scenario (logged as the "init" row).
static LinkState
MbbP1Weak (const LinkState &p1)
{
  LinkState s = {1, 100, p1.loss, false};
  return s;
}

static LinkState
WithCut (LinkState s, bool cut)
{
  s.cut = cut;
  return s;
}

// Schedules the link events of one scenario (app times). Events at or after
// maxSimTime are never applied; they are listed in one stderr warning line.
void
ScheduleScenario (const std::string &scenario, const std::string &profile, double hoStart, double hoDur)
{
  std::vector<ScenarioEvent> ev;
  const LinkState p0 = g_normal[0];
  const LinkState p1 = g_normal[1];
  if (scenario == "none")
    {
    }
  else if (scenario == "ho_fade")
    {
      for (uint32_t i = 0; i < 4; ++i)
        {
          std::ostringstream label;
          label << "fade_stage" << i;
          ev.push_back ({hoStart + i * hoDur / 4, 0, FadeStage (profile, i), label.str ()});
        }
      ev.push_back ({hoStart + hoDur + 3, 0, p0, "fade_recover"});
    }
  else if (scenario == "ho_blackout")
    {
      ev.push_back ({hoStart, 0, WithCut (p0, true), "blackout_cut"});
      ev.push_back ({hoStart + hoDur, 0, p0, "blackout_recover"});
    }
  else if (scenario == "ho_mbb_emul")
    {
      LinkState p0Fade = FadeStage (profile, 3);
      ev.push_back ({hoStart, 1, p1, "mbb_p1_up"});
      ev.push_back ({hoStart + hoDur, 0, p0Fade, "mbb_p0_degrade"});
      ev.push_back ({hoStart + hoDur + 1, 0, WithCut (p0Fade, true), "mbb_p0_cut"});
    }
  else if (scenario == "ho_long")
    {
      LinkState p0Out = FadeStage (profile, 2);
      LinkState p1Shield = (profile == "wifi5g") ? LinkState {2.5, 72, 0.06, false}
                                                 : LinkState {2, 90, 0.06, false};
      ev.push_back ({hoStart, 0, p0Out, "long_p0_degrade"});
      ev.push_back ({hoStart + 10, 0, WithCut (p0Out, true), "long_p0_cut"});
      ev.push_back ({hoStart + 10 + hoDur, 0, p0Out, "long_p0_recover"});
      ev.push_back ({hoStart + 20, 1, p1Shield, "long_p1_shield"});
      ev.push_back ({hoStart + 20, 0, p0, "long_p0_return"});
    }
  else
    {
      NS_FATAL_ERROR ("Unknown --scenario '" << scenario
                      << "' (expected none | ho_fade | ho_blackout | ho_mbb_emul | ho_long)");
    }

  std::ostringstream dropped;
  for (const ScenarioEvent &e : ev)
    {
      if (e.tApp >= g_maxSimTime)
        {
          dropped << " " << e.label << "@" << e.tApp;
          continue;
        }
      ScheduleLinkState (e.tApp, e.k, e.s, e.label);
    }
  if (!dropped.str ().empty ())
    {
      std::cerr << "warning: events at or after maxSimTime " << g_maxSimTime
                << " s are not applied:" << dropped.str () << std::endl;
    }
}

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

// Path of a data-direction flow (client -> server), or -1. Path = second octet - 1.
static int
DataFlowPath (const Ipv4FlowClassifier::FiveTuple &t, const std::vector<PathLinks> &paths)
{
  for (uint32_t k = 0; k < paths.size (); ++k)
    {
      if (t.destinationAddress == paths[k].srvAddr)
        {
          int path = static_cast<int> ((t.destinationAddress.Get () >> 16) & 0xff) - 1;
          int srcPath = static_cast<int> ((t.sourceAddress.Get () >> 16) & 0xff) - 1;
          if (srcPath != path)
            {
              NS_LOG_WARN ("Flow " << t.sourceAddress << " -> " << t.destinationAddress
                           << " crosses paths");
            }
          return path;
        }
    }
  return -1;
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

// ---- time-series tracking (--tsLog, design check-4) ----
// Sender-side (client) per-path state sampled every --tsInterval and written to
// timeseries.csv; optional NetSimulyzer graphs and NetAnim node counters.
// Everything here only reads state: protected members of QuicSocketBase are reached with
// member pointers (QuicPeek), in-flight is read from the tx buffer (QuicSocketBase::
// BytesInFlight would also write m_tcb->m_bytesInFlight, which Peekaboo reads), traces are
// passive. SRTT from the code (m_smoothedRtt) is logged as is; it is known to be wrong
// (integer division, bug list 4), so an EWMA of the RTT samples is logged next to it.
struct QuicPeek : public QuicSocketBase
{
  static std::vector<Ptr<MpQuicSubFlow> > QuicSocketBase::*Subflows ()
  {
    return &QuicPeek::m_subflows;
  }
  static Ptr<QuicSocketTxBuffer> QuicSocketBase::*TxBuffer ()
  {
    return &QuicPeek::m_txBuffer;
  }
};

struct TsPath
{
  bool rttHooked = false;
  double srtt = -1;        // EWMA of RTT samples (ms), RFC 6298 gains
  double rttvar = 0;
  uint64_t retxBytes = 0;  // STREAM bytes sent again (offset below the highest sent)
  uint64_t retxFrames = 0;
  uint64_t dropData = 0;   // packets dropped on the bottleneck, data direction (router B rx)
  uint64_t dropAck = 0;    // packets dropped on the bottleneck, ACK direction (router A rx)
  std::vector<Ptr<netsimulyzer::XYSeries> > ns;   // NetSimulyzer series of this path
};

struct TsState
{
  bool on = false;
  double interval = 0.1;
  double stop = 0;
  Ptr<Application> app;
  Ptr<QuicSocketBase> sock;
  std::ofstream out;
  std::vector<TsPath> p;
  std::map<uint64_t, uint64_t> maxOffset;   // per stream: highest offset + length sent
  FlowMonitorHelper *fm = 0;
  Ptr<FlowMonitor> mon;
  const std::vector<PathLinks> *paths = 0;
  AnimationInterface *anim = 0;
  std::vector<uint32_t> animCounters;
};
static TsState g_ts;

// One chart (NetSimulyzer collection / NetAnim counter) per variable, P0 and P1 in each.
enum TsSeries
{
  TS_TX, TS_RX, TS_CWND, TS_INFLIGHT, TS_RTT, TS_SRTT_CODE, TS_SRTT_EWMA, TS_RETX_B, TS_RETX_N,
  TS_LOST_MARKED, TS_DROP_DATA, TS_DROP_ACK, TS_TLP, TS_RTO, TS_ALARM, TS_STATE, TS_N
};
struct TsVarDef
{
  const char *title;   // chart title
  const char *shortName;
  bool step;           // counters and states are drawn as steps
};
static const TsVarDef g_tsVar[TS_N] = {
  {"Sent bytes per path, data direction (MB, cumulative)", "tx MB", false},
  {"Received bytes per path, data direction (MB, cumulative)", "rx MB", false},
  {"Congestion window per path (KB)", "cwnd KB", false},
  {"Bytes in flight per path (KB)", "in-flight KB", false},
  {"RTT sample per path (ms)", "RTT sample ms", false},
  {"SRTT used by the code per path (ms, integer-division bug)", "SRTT code ms", false},
  {"SRTT recomputed as EWMA of RTT samples per path (ms)", "SRTT EWMA ms", false},
  {"Retransmitted STREAM bytes per path (KB, cumulative)", "retx KB", true},
  {"Retransmitted STREAM frames per path (cumulative)", "retx frames", true},
  {"Bytes marked lost by the sender, not yet acked per path (KB)", "lost marked KB", true},
  {"Bottleneck drops, data direction, per path (packets, cumulative)", "drops data", true},
  {"Bottleneck drops, ACK direction, per path (packets, cumulative)", "drops ACK", true},
  {"TLP count per path", "TLP count", true},
  {"RTO count per path", "RTO count", true},
  {"Loss-detection alarm running per path (1 = running)", "alarm running", true},
  {"Subflow state per path (0 Validating, 1 Active, 2 Closing, 3 Closed)", "subflow state", true}};

static void
TsRtt (uint32_t k, Time, Time v)
{
  double r = v.GetSeconds () * 1000.0;
  if (r <= 0 || k >= g_ts.p.size ())
    {
      return;
    }
  TsPath &tp = g_ts.p[k];
  if (tp.srtt < 0)
    {
      tp.srtt = r;
      tp.rttvar = r / 2;
    }
  else
    {
      tp.rttvar = 0.75 * tp.rttvar + 0.25 * std::fabs (tp.srtt - r);
      tp.srtt = 0.875 * tp.srtt + 0.125 * r;
    }
}

static void
TsDrop (uint32_t k, bool data, Ptr<const Packet>)
{
  if (k < g_ts.p.size ())
    {
      (data ? g_ts.p[k].dropData : g_ts.p[k].dropAck)++;
    }
}

// Client IPv4 "SendOutgoing" (before fragmentation, packet starts at the UDP header).
static void
TsClientTx (const Ipv4Header &ip, Ptr<const Packet> p, uint32_t iface)
{
  if (iface == 0 || iface > g_ts.p.size () || ip.GetProtocol () != UdpL4Protocol::PROT_NUMBER)
    {
      return;
    }
  Ptr<Packet> c = p->Copy ();
  UdpHeader udp;
  c->RemoveHeader (udp);
  QuicHeader qh;
  c->RemoveHeader (qh);
  if (!qh.IsShort ())
    {
      return;
    }
  TsPath &tp = g_ts.p[iface - 1];
  while (c->GetSize () > 0)
    {
      QuicSubheader sub;
      if (c->RemoveHeader (sub) == 0)
        {
          break;
        }
      uint64_t len = sub.GetLength ();
      if (sub.IsStream () && sub.GetStreamId () != 0 && len > 0)
        {
          uint64_t &hi = g_ts.maxOffset[sub.GetStreamId ()];
          uint64_t start = sub.GetOffset ();
          if (start < hi)
            {
              tp.retxBytes += std::min (hi, start + len) - start;
              tp.retxFrames++;
            }
          hi = std::max (hi, start + len);
        }
      if (len > c->GetSize ())
        {
          break;
        }
      c->RemoveAtStart (len);
    }
}

static void
TsSample ()
{
  double now = Simulator::Now ().GetSeconds ();
  double tApp = now - g_commStart;
  if (!g_ts.sock && g_ts.app)
    {
      Ptr<MpquicBulkSendApplication> a = DynamicCast<MpquicBulkSendApplication> (g_ts.app);
      if (a)
        {
          g_ts.sock = DynamicCast<QuicSocketBase> (a->GetSocket ());
        }
    }
  // per-path data-direction FlowMonitor counters
  std::vector<uint64_t> tx (g_ts.p.size (), 0), rx (g_ts.p.size (), 0);
  Ptr<Ipv4FlowClassifier> cls = DynamicCast<Ipv4FlowClassifier> (g_ts.fm->GetClassifier ());
  FlowMonitor::FlowStatsContainer st = g_ts.mon->GetFlowStats ();
  for (FlowMonitor::FlowStatsContainer::const_iterator i = st.begin (); i != st.end (); ++i)
    {
      int k = DataFlowPath (cls->FindFlow (i->first), *g_ts.paths);
      if (k >= 0 && k < static_cast<int> (g_ts.p.size ()))
        {
          tx[k] += i->second.txBytes;
          rx[k] += i->second.rxBytes;
        }
    }
  if (g_ts.sock)
    {
      std::vector<Ptr<MpQuicSubFlow> > &sf = (*g_ts.sock).*QuicPeek::Subflows ();
      Ptr<QuicSocketTxBuffer> txb = (*g_ts.sock).*QuicPeek::TxBuffer ();
      for (uint32_t k = 0; k < g_ts.p.size () && k < sf.size (); ++k)
        {
          TsPath &tp = g_ts.p[k];
          Ptr<QuicSocketState> tcb = sf[k]->m_tcb;
          if (!tp.rttHooked)
            {
              tcb->TraceConnectWithoutContext ("RTT", MakeBoundCallback (&TsRtt, k));
              tp.rttHooked = true;
            }
          double cwnd = tcb->m_cWnd.Get ();
          double inflight = txb->BytesInFlight (k);
          double rtt = tcb->m_lastRtt.Get ().GetSeconds () * 1000.0;
          double srttCode = tcb->m_smoothedRtt.GetSeconds () * 1000.0;
          bool alarm = tcb->m_lossDetectionAlarm.IsRunning ();
          double lostMarked = txb->GetLost (k);   // read-only loop over the sent list
          int state = static_cast<int> (sf[k]->m_subflowState.Get ());
          g_ts.out << tApp << "," << k << "," << static_cast<int> (sf[k]->m_subflowState.Get ()) << ","
                   << cwnd << "," << tcb->m_ssThresh.Get () << "," << inflight << "," << rtt << ","
                   << srttCode << "," << tcb->m_rttVar.GetSeconds () * 1000.0 << ","
                   << (tp.srtt < 0 ? 0 : tp.srtt) << "," << tp.rttvar << ","
                   << static_cast<int> (tcb->m_congState.Get ()) << "," << tcb->m_tlpCount << ","
                   << tcb->m_rtoCount << "," << (alarm ? 1 : 0) << "," << unsigned (tcb->m_alarmType) << ","
                   << tx[k] << "," << rx[k] << "," << tp.retxBytes << "," << tp.retxFrames << ","
                   << tp.dropData << "," << tp.dropAck << "," << lostMarked << "\n";
          double v[TS_N];
          v[TS_TX] = tx[k] / 1e6;
          v[TS_RX] = rx[k] / 1e6;
          v[TS_CWND] = cwnd / 1000.0;
          v[TS_INFLIGHT] = inflight / 1000.0;
          v[TS_RTT] = rtt;
          v[TS_SRTT_CODE] = srttCode;
          v[TS_SRTT_EWMA] = tp.srtt < 0 ? 0 : tp.srtt;
          v[TS_RETX_B] = tp.retxBytes / 1000.0;
          v[TS_RETX_N] = tp.retxFrames;
          v[TS_LOST_MARKED] = lostMarked / 1000.0;
          v[TS_DROP_DATA] = tp.dropData;
          v[TS_DROP_ACK] = tp.dropAck;
          v[TS_TLP] = tcb->m_tlpCount;
          v[TS_RTO] = tcb->m_rtoCount;
          v[TS_ALARM] = alarm ? 1 : 0;
          v[TS_STATE] = state;
          if (!tp.ns.empty ())
            {
              for (uint32_t j = 0; j < TS_N; ++j)
                {
                  tp.ns[j]->Append (now, v[j]);
                }
            }
          if (g_ts.anim)
            {
              uint32_t node = (*g_ts.paths)[k].neck.Get (0)->GetNode ()->GetId ();
              for (uint32_t j = 0; j < g_ts.animCounters.size (); ++j)
                {
                  g_ts.anim->UpdateNodeCounter (g_ts.animCounters[j], node, v[j]);
                }
            }
        }
    }
  if (now + g_ts.interval <= g_ts.stop + 1e-9)
    {
      Simulator::Schedule (Seconds (g_ts.interval), &TsSample);
    }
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
  cmd.AddValue ("SchedulerType", "scheduler type (0 - ROUND_ROBIN, 1 - MIN_RTT, 2 - BLEST, 3 - ECF, 4 - Peekaboo)", schedulerType);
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
  g_commStart = commStart;
  g_maxSimTime = maxSimTime;
  g_dataSize = static_cast<uint64_t> (dataSize);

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

  SystemPath::MakeDirectories (outPrefix);
  g_events.open ((outPrefix + "/events.csv").c_str ());
  g_events << std::setprecision (9);
  g_events << "t_app_s,path,label,rate_mbps,delay_ms,loss,cut" << std::endl;
  InstallErrorModels (paths);

  // NetSimulyzer: orchestrator and event log are created before the "init" rows so
  // the initial link states appear in the log too. Writes the JSON on Simulator::Destroy.
  Ptr<netsimulyzer::Orchestrator> nsOrch;
  if (!netsimFile.empty ())
    {
      nsOrch = CreateObject<netsimulyzer::Orchestrator> (netsimFile);
      nsOrch->SetAttribute ("PollMobility", BooleanValue (false));   // positions are fixed
      g_nsLog = CreateObject<netsimulyzer::LogStream> (nsOrch);
      g_nsLog->SetAttribute ("Name", StringValue ("Link events (app time)"));
    }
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

  // Fixed positions for NetAnim and NetSimulyzer (constant-position mobility, no randomness).
  if (!animFile.empty () || !netsimFile.empty ())
    {
      AnimationInterface::SetConstantPosition (cli, 0, 50);
      AnimationInterface::SetConstantPosition (srv, 100, 50);
      for (uint32_t k = 0; k < paths.size (); ++k)
        {
          AnimationInterface::SetConstantPosition (paths[k].neck.Get (0)->GetNode (), 30, 20 + 30 * k);
          AnimationInterface::SetConstantPosition (paths[k].neck.Get (1)->GetNode (), 70, 20 + 30 * k);
        }
    }

  // NetSimulyzer (only with --netsim): node models, per-path data throughput at router B
  // (after the data-direction loss model) and app-level received throughput, one graph.
  if (nsOrch)
    {
      netsimulyzer::NodeConfigurationHelper nodeHelper (nsOrch);
      nodeHelper.Set ("Height", netsimulyzer::OptionalValue<double> (6.0));
      nodeHelper.Set ("Model", netsimulyzer::models::SMARTPHONE_VALUE);
      nodeHelper.Set ("Name", StringValue ("Client (sender)"));
      nodeHelper.Install (cli);
      nodeHelper.Set ("Model", netsimulyzer::models::SERVER_VALUE);
      nodeHelper.Set ("Name", StringValue ("Server (sink)"));
      nodeHelper.Install (srv);
      nodeHelper.Set ("Model", netsimulyzer::models::CELL_TOWER_POLE_VALUE);
      for (uint32_t k = 0; k < paths.size (); ++k)
        {
          std::ostringstream a, b;
          a << "P" << k << "-A";
          b << "P" << k << "-B";
          nodeHelper.Set ("Name", StringValue (a.str ()));
          nodeHelper.Install (paths[k].neck.Get (0)->GetNode ());
          nodeHelper.Set ("Name", StringValue (b.str ()));
          nodeHelper.Install (paths[k].neck.Get (1)->GetNode ());
        }

      const netsimulyzer::Color3Value colors[] = {netsimulyzer::BLUE_VALUE, netsimulyzer::RED_VALUE,
                                    netsimulyzer::GREEN_VALUE, netsimulyzer::ORANGE_VALUE,
                                    netsimulyzer::PURPLE_VALUE};
      Ptr<netsimulyzer::SeriesCollection> coll = CreateObject<netsimulyzer::SeriesCollection> (nsOrch);
      coll->SetAttribute ("Name", StringValue ("Throughput (Mb/s): per path and app"));
      for (uint32_t k = 0; k < paths.size (); ++k)
        {
          std::ostringstream n;
          n << "P" << k << " data rx at router B";
          Ptr<netsimulyzer::ThroughputSink> ts = CreateObject<netsimulyzer::ThroughputSink> (nsOrch, n.str ());
          ts->SetUnit (netsimulyzer::ThroughputSink::MBit);
          ts->SetInterval (Seconds (netsimInterval));
          ts->GetSeries ()->SetAttribute ("Color", colors[k % 5]);
          paths[k].neck.Get (1)->TraceConnectWithoutContext ("MacRx", MakeBoundCallback (&NsDevRx, ts));
          coll->Add (ts->GetSeries ());
        }
      Ptr<netsimulyzer::ThroughputSink> appTs = CreateObject<netsimulyzer::ThroughputSink> (nsOrch, "App rx (sink)");
      appTs->SetUnit (netsimulyzer::ThroughputSink::MBit);
      appTs->SetInterval (Seconds (netsimInterval));
      appTs->GetSeries ()->SetAttribute ("Color", netsimulyzer::BLACK_VALUE);
      sinkApps.Get (0)->TraceConnectWithoutContext ("Rx", MakeBoundCallback (&NsAppRx, appTs));
      coll->Add (appTs->GetSeries ());

      // 3D view: a colored logical link per bottleneck (the module already draws the
      // point-to-point links in gray) and transmission bubbles.
      netsimulyzer::LogicalLinkHelper linkHelper (nsOrch);
      const netsimulyzer::Color3 pathColors[] = {netsimulyzer::BLUE, netsimulyzer::RED, netsimulyzer::GREEN,
                                                 netsimulyzer::ORANGE, netsimulyzer::PURPLE};
      g_nsPathColor.clear ();
      g_nsLinks.clear ();
      g_pathCut.assign (paths.size (), false);
      for (uint32_t k = 0; k < paths.size (); ++k)
        {
          Ptr<Node> ra = paths[k].neck.Get (0)->GetNode ();
          Ptr<Node> rb = paths[k].neck.Get (1)->GetNode ();
          g_nsPathColor.push_back (pathColors[k % 5]);
          g_nsLinks.push_back (linkHelper.Link (ra, rb, pathColors[k % 5]));
          auto dataTx = std::make_shared<NsTxBubble> ();
          dataTx->path = k;
          dataTx->node = ra->GetObject<netsimulyzer::NodeConfiguration> ();
          dataTx->color = pathColors[k % 5];
          dataTx->size = 8.0;
          dataTx->interval = netsimInterval;
          paths[k].neck.Get (0)->TraceConnectWithoutContext ("MacTx", MakeBoundCallback (&NsTx, dataTx));
          auto ackTx = std::make_shared<NsTxBubble> ();
          ackTx->path = k;
          ackTx->node = rb->GetObject<netsimulyzer::NodeConfiguration> ();
          ackTx->color = netsimulyzer::GRAY_50;
          ackTx->size = 4.0;
          ackTx->interval = netsimInterval;
          paths[k].neck.Get (1)->TraceConnectWithoutContext ("MacTx", MakeBoundCallback (&NsTx, ackTx));
        }
      // Apply the current link state colors (the init states were applied before the links existed).
      for (uint32_t k = 0; k < paths.size (); ++k)
        {
          g_nsLinks[k]->SetColor (g_nsPathColor[k]);
        }

      // ACK view: MP_ACK frames per path and link, ACK-only packets, MP_ACKs at the server.
      const uint32_t n = paths.size ();
      g_ack.interval = netsimInterval;
      g_ack.stop = stopTime;
      g_ack.srvAck.assign (n, std::vector<uint32_t> (n, 0));
      g_ack.srvAckOnly.assign (n, 0);
      g_ack.cliAck.assign (n, 0);
      g_ack.crossLogged.assign (n, std::vector<bool> (n, false));
      g_ack.srvAckSeries.assign (n, std::vector<Ptr<netsimulyzer::XYSeries> > (n));
      g_ack.srvAckOnlySeries.resize (n);
      g_ack.cliAckSeries.resize (n);
      const netsimulyzer::Color3Value crossColors[] = {netsimulyzer::ORANGE_VALUE, netsimulyzer::PURPLE_VALUE,
                                                      netsimulyzer::YELLOW_VALUE, netsimulyzer::DARK_GREEN_VALUE};
      Ptr<netsimulyzer::SeriesCollection> srvColl = CreateObject<netsimulyzer::SeriesCollection> (nsOrch);
      srvColl->SetAttribute ("Name", StringValue ("MP_ACK frames/s arriving at the client, by path and link"));
      Ptr<netsimulyzer::SeriesCollection> cliColl = CreateObject<netsimulyzer::SeriesCollection> (nsOrch);
      cliColl->SetAttribute ("Name", StringValue ("MP_ACK frames/s arriving at the server, by link"));
      uint32_t cross = 0;
      for (uint32_t k = 0; k < n; ++k)
        {
          for (uint32_t j = 0; j < n; ++j)
            {
              std::ostringstream nm;
              nm << "MP_ACK(P" << j << ") via link P" << k;
              g_ack.srvAckSeries[k][j] = NsMakeSeries (nsOrch, nm.str (),
                                                       j == k ? colors[k % 5] : crossColors[cross++ % 4]);
              srvColl->Add (g_ack.srvAckSeries[k][j]);
            }
          std::ostringstream o, c;
          o << "ACK-only packets via link P" << k;
          g_ack.srvAckOnlySeries[k] = NsMakeSeries (nsOrch, o.str (), k == 0 ? netsimulyzer::DARK_BLUE_VALUE
                                                                             : netsimulyzer::DARK_RED_VALUE);
          srvColl->Add (g_ack.srvAckOnlySeries[k]);
          c << "MP_ACK at server via link P" << k;
          g_ack.cliAckSeries[k] = NsMakeSeries (nsOrch, c.str (), colors[k % 5]);
          cliColl->Add (g_ack.cliAckSeries[k]);
        }
      cli->GetObject<Ipv4L3Protocol> ()->TraceConnectWithoutContext ("LocalDeliver", MakeCallback (&NsAckSrvRx));
      srv->GetObject<Ipv4L3Protocol> ()->TraceConnectWithoutContext ("LocalDeliver", MakeCallback (&NsAckCliRx));
      Simulator::Schedule (Seconds (netsimInterval), &NsAckFlush);
    }

  // NetAnim (only with --anim): no packet metadata, window in app time.
  AnimationInterface *anim = 0;
  if (!animFile.empty ())
    {
      anim = new AnimationInterface (animFile);
      anim->SetMaxPktsPerTraceFile (10000000);   // default 100,000 would roll over to a new file silently
      anim->EnablePacketMetadata (animMeta);
      anim->SetStartTime (Seconds (commStart + animStart));
      anim->SetStopTime (Seconds (commStart + animStop));
      anim->UpdateNodeDescription (cli, "Client");
      anim->UpdateNodeDescription (srv, "Server");
      for (uint32_t k = 0; k < paths.size (); ++k)
        {
          std::ostringstream a, b;
          a << "P" << k << "-A";
          b << "P" << k << "-B";
          anim->UpdateNodeDescription (paths[k].neck.Get (0)->GetNode (), a.str ());
          anim->UpdateNodeDescription (paths[k].neck.Get (1)->GetNode (), b.str ());
        }
    }

  // Time-series tracking (after NetAnim and NetSimulyzer setup, before Run).
  if (tsLog)
    {
      const uint32_t n = paths.size ();
      g_ts.on = true;
      g_ts.interval = tsInterval;
      g_ts.stop = stopTime;
      g_ts.app = sourceApps.Get (0);
      g_ts.fm = &flowmon;
      g_ts.mon = monitor;
      g_ts.paths = &paths;
      g_ts.p.assign (n, TsPath ());
      g_ts.out.open ((outPrefix + "/timeseries.csv").c_str ());
      g_ts.out << std::setprecision (9);
      g_ts.out << "t_app_s,path,subflow_state,cwnd_B,ssthresh_B,inflight_B,rtt_last_ms,srtt_code_ms,"
                  "rttvar_code_ms,srtt_ewma_ms,rttvar_ewma_ms,cong_state,tlp_count,rto_count,alarm_running,"
                  "alarm_type,tx_bytes,rx_bytes,retx_bytes,retx_frames,drop_data_pkts,drop_ack_pkts,lost_marked_B\n";
      for (uint32_t k = 0; k < n; ++k)
        {
          paths[k].neck.Get (1)->TraceConnectWithoutContext ("PhyRxDrop", MakeBoundCallback (&TsDrop, k, true));
          paths[k].neck.Get (0)->TraceConnectWithoutContext ("PhyRxDrop", MakeBoundCallback (&TsDrop, k, false));
        }
      cli->GetObject<Ipv4L3Protocol> ()->TraceConnectWithoutContext ("SendOutgoing", MakeCallback (&TsClientTx));

      if (nsOrch)
        {
          // One graph per variable; P0 and P1 differ by color and point shape (the viewer
          // draws every line thin and solid, without width or dash options).
          const netsimulyzer::Color3Value pal[4] = {netsimulyzer::BLUE_VALUE, netsimulyzer::RED_VALUE,
                                                    netsimulyzer::GREEN_VALUE, netsimulyzer::ORANGE_VALUE};
          const netsimulyzer::XYSeries::PointMode mark[4] = {
            netsimulyzer::XYSeries::Disk, netsimulyzer::XYSeries::Square, netsimulyzer::XYSeries::Triangle,
            netsimulyzer::XYSeries::Diamond};
          for (uint32_t k = 0; k < n; ++k)
            {
              g_ts.p[k].ns.resize (TS_N);
            }
          for (uint32_t j = 0; j < TS_N; ++j)
            {
              Ptr<netsimulyzer::SeriesCollection> coll = CreateObject<netsimulyzer::SeriesCollection> (nsOrch);
              coll->SetAttribute ("Name", StringValue (g_tsVar[j].title));
              for (uint32_t k = 0; k < n; ++k)
                {
                  std::ostringstream nm;
                  nm << "P" << k << " " << g_tsVar[j].shortName;
                  Ptr<netsimulyzer::XYSeries> xs = NsMakeSeries (nsOrch, nm.str (), pal[k % 4]);
                  xs->SetAttribute ("PointMode", EnumValue (mark[k % 4]));
                  xs->SetAttribute ("PointColor",
                                    netsimulyzer::OptionalValue<netsimulyzer::Color3> (pal[k % 4].Get ()));
                  if (g_tsVar[j].step)
                    {
                      xs->SetAttribute ("Connection", EnumValue (netsimulyzer::XYSeries::StepFloor));
                    }
                  PointerValue y;
                  xs->GetAttribute ("YAxis", y);
                  y.Get<netsimulyzer::ValueAxis> ()->SetAttribute ("Name", StringValue (g_tsVar[j].shortName));
                  g_ts.p[k].ns[j] = xs;
                  coll->Add (xs);
                }
            }
        }
      if (anim)
        {
          for (uint32_t j = 0; j < TS_N; ++j)
            {
              g_ts.animCounters.push_back (
                anim->AddNodeCounter (g_tsVar[j].shortName, AnimationInterface::DOUBLE_COUNTER));
            }
          g_ts.anim = anim;
        }
      Simulator::Schedule (Seconds (commStart + tsInterval), &TsSample);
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
  g_nsLog = 0;
  if (g_ts.on)
    {
      g_ts.out.close ();
      g_ts.sock = 0;
      g_ts.app = 0;
      g_ts.mon = 0;
      g_ts.anim = 0;
    }
  g_nsLinks.clear ();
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
  sum << ",sim_wall_s" << std::endl;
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
  sum << "," << simWall << std::endl;
  sum.close ();

  std::cout << "mpquic-sched-lab: profile=" << profile << " scenario=" << scenario
            << " scheduler=" << schedulerType << " seed=" << seed
            << " completed=" << (g_completed ? 1 : 0) << " rx_bytes=" << g_rxBytes
            << " sim_end_app_s=" << simEnd - commStart << std::endl;
  return 0;
}
