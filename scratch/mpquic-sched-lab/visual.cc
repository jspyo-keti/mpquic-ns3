/* -*- Mode:C++; c-file-style:"gnu"; indent-tabs-mode:nil; -*- */
#include "visual.h"
#include "link-state.h"

// NetSimulyzer event log (only with --netsim); null otherwise.
static Ptr<netsimulyzer::LogStream> g_nsLog;
// NetSimulyzer 3D view (only with --netsim): one logical link per bottleneck (gray while
// cut); sampled router transmissions go to netsim-tx.csv (input of 3w-4w/netsim_packets.py).
static std::vector<Ptr<netsimulyzer::LogicalLink> > g_nsLinks;
static std::vector<netsimulyzer::Color3> g_nsPathColor;
static std::vector<bool> g_pathCut;      // current cut state per path (netsim-tx.csv)
static std::ofstream g_nsTx;             // netsim-tx.csv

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

// Sampled router transmissions (only with --netsim): at most one per interval per router
// device (data direction at router A, ACK direction at router B), written to netsim-tx.csv.
// Nothing is drawn in the 3D view; 3w-4w/netsim_packets.py turns the rows into flying packets.
struct NsTxSample
{
  uint32_t path;
  uint32_t node;
  bool data;
  double interval;
  double last = -1;
};

void
NsTx (std::shared_ptr<NsTxSample> b, Ptr<const Packet>)
{
  double now = Simulator::Now ().GetSeconds ();
  // While the path is cut every transmission is written: these few packets (TLP probes)
  // are lost and would otherwise be hidden by the sampling.
  bool cut = b->path < g_pathCut.size () && g_pathCut[b->path];
  if (!cut && b->last >= 0 && now - b->last < b->interval)
    {
      return;
    }
  b->last = now;
  g_nsTx << Simulator::Now ().GetNanoSeconds () << "," << b->node << "," << b->path << ","
         << (b->data ? 1 : 0) << "," << (cut ? 1 : 0) << "\n";
}

// NetSimulyzer ACK view (only with --netsim). QUIC packets above the 1500 B MTU
// (MaxPacketSize=1460) are IP-fragmented, so frames are counted on the receiving host after reassembly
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
          m << BothTimes () << "  first MP_ACK of P"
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

static void
NsNameAxes (Ptr<netsimulyzer::XYSeries> s, const std::string &xName, const std::string &yName)
{
  PointerValue x, y;
  s->GetAttribute ("XAxis", x);
  s->GetAttribute ("YAxis", y);
  x.Get<netsimulyzer::ValueAxis> ()->SetAttribute ("Name", StringValue (xName));
  y.Get<netsimulyzer::ValueAxis> ()->SetAttribute ("Name", StringValue (yName));
}

Ptr<netsimulyzer::XYSeries>
NsMakeSeries (Ptr<netsimulyzer::Orchestrator> orch, const std::string &name,
              const netsimulyzer::Color3Value &color)
{
  Ptr<netsimulyzer::XYSeries> s = CreateObject<netsimulyzer::XYSeries> (orch);
  s->SetAttribute ("Name", StringValue (name));
  s->SetAttribute ("Legend", StringValue (name));
  s->SetAttribute ("Color", color);
  NsNameAxes (s, "시뮬레이션 시각 (s)", "초당 개수");
  return s;
}

void
SetLayout (Ptr<Node> cli, Ptr<Node> srv, const std::vector<PathLinks> &paths, LayoutFor tool)
{
  // NetAnim: path k at y = 20 + 30k (P0 on top, y grows downward). NetSimulyzer: the same
  // picture mirrored (y grows upward). Constant positions, no randomness.
  const double top = 20;
  const double bottom = 20 + 30.0 * (paths.size () - 1);
  const double mid = (top + bottom) / 2;
  for (uint32_t k = 0; k < paths.size (); ++k)
    {
      double y = top + 30.0 * k;
      if (tool == LAYOUT_NETSIM)
        {
          y = top + bottom - y;
        }
      AnimationInterface::SetConstantPosition (paths[k].neck.Get (0)->GetNode (), 30, y);
      AnimationInterface::SetConstantPosition (paths[k].neck.Get (1)->GetNode (), 70, y);
    }
  AnimationInterface::SetConstantPosition (cli, 0, mid);
  AnimationInterface::SetConstantPosition (srv, 100, mid);
}

Ptr<netsimulyzer::Orchestrator>
NetsimCreate (const std::string &netsimFile)
{
  Ptr<netsimulyzer::Orchestrator> nsOrch;
  if (netsimFile.empty ())
    {
      return nsOrch;
    }
  nsOrch = CreateObject<netsimulyzer::Orchestrator> (netsimFile);
  nsOrch->SetAttribute ("PollMobility", BooleanValue (false));   // positions are fixed
  g_nsLog = CreateObject<netsimulyzer::LogStream> (nsOrch);
  g_nsLog->SetAttribute ("Name", StringValue ("링크 이벤트"));
  return nsOrch;
}

std::string
BothTimes ()
{
  double now = Simulator::Now ().GetSeconds ();
  std::ostringstream m;
  m << "시뮬레이션 " << now << " s (";
  if (now < g_commStart)
    {
      m << "앱 시작 전)";
    }
  else
    {
      m << "앱 " << now - g_commStart << " s)";
    }
  return m.str ();
}

void
VisualLinkState (uint32_t k, bool cut, const std::string &logLine)
{
  if (k < g_pathCut.size ())
    {
      g_pathCut[k] = cut;
    }
  if (k < g_nsLinks.size ())
    {
      g_nsLinks[k]->SetColor (cut ? netsimulyzer::GRAY_50 : g_nsPathColor[k]);
    }
  if (g_nsLog)
    {
      g_nsLog->Write (logLine);
    }
}

void
VisualPathOpen (uint32_t k, bool open)
{
  if (k < g_nsLinks.size ())
    {
      g_nsLinks[k]->SetColor (open ? g_nsPathColor[k] : netsimulyzer::GRAY_50);
    }
}

void
NetsimSetup (Ptr<netsimulyzer::Orchestrator> nsOrch, Ptr<Node> cli, Ptr<Node> srv,
             const std::vector<PathLinks> &paths, Ptr<Application> sinkApp, double netsimInterval,
             double stopTime, const std::string &outPrefix)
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
  coll->SetAttribute ("Name", StringValue ("경로별·앱 수신 처리량 (Mb/s)"));
  for (uint32_t k = 0; k < paths.size (); ++k)
    {
      std::ostringstream n;
      n << "P" << k << " 수신 (라우터 B)";
      Ptr<netsimulyzer::ThroughputSink> ts = CreateObject<netsimulyzer::ThroughputSink> (nsOrch, n.str ());
      ts->SetUnit (netsimulyzer::ThroughputSink::MBit);
      ts->SetInterval (Seconds (netsimInterval));
      ts->GetSeries ()->SetAttribute ("Color", colors[k % 5]);
      NsNameAxes (ts->GetSeries (), "시뮬레이션 시각 (s)", "처리량 (Mb/s)");
      paths[k].neck.Get (1)->TraceConnectWithoutContext ("MacRx", MakeBoundCallback (&NsDevRx, ts));
      coll->Add (ts->GetSeries ());
    }
  Ptr<netsimulyzer::ThroughputSink> appTs = CreateObject<netsimulyzer::ThroughputSink> (nsOrch, "앱 수신 (서버)");
  appTs->SetUnit (netsimulyzer::ThroughputSink::MBit);
  appTs->SetInterval (Seconds (netsimInterval));
  appTs->GetSeries ()->SetAttribute ("Color", netsimulyzer::BLACK_VALUE);
  NsNameAxes (appTs->GetSeries (), "시뮬레이션 시각 (s)", "처리량 (Mb/s)");
  sinkApp->TraceConnectWithoutContext ("Rx", MakeBoundCallback (&NsAppRx, appTs));
  coll->Add (appTs->GetSeries ());

  // 3D view: a colored logical link per bottleneck (the module already draws the
  // point-to-point links in gray); sampled transmissions to netsim-tx.csv.
  netsimulyzer::LogicalLinkHelper linkHelper (nsOrch);
  const netsimulyzer::Color3 pathColors[] = {netsimulyzer::BLUE, netsimulyzer::RED, netsimulyzer::GREEN,
                                             netsimulyzer::ORANGE, netsimulyzer::PURPLE};
  g_nsPathColor.clear ();
  g_nsLinks.clear ();
  g_pathCut.assign (paths.size (), false);
  g_nsTx.open ((outPrefix + "/netsim-tx.csv").c_str ());
  g_nsTx << "t_sim_ns,node,path,data,cut\n";
  for (uint32_t k = 0; k < paths.size (); ++k)
    {
      Ptr<Node> ra = paths[k].neck.Get (0)->GetNode ();
      Ptr<Node> rb = paths[k].neck.Get (1)->GetNode ();
      g_nsPathColor.push_back (pathColors[k % 5]);
      g_nsLinks.push_back (linkHelper.Link (ra, rb, pathColors[k % 5]));
      auto dataTx = std::make_shared<NsTxSample> ();
      dataTx->path = k;
      dataTx->node = ra->GetId ();
      dataTx->data = true;
      dataTx->interval = netsimInterval;
      paths[k].neck.Get (0)->TraceConnectWithoutContext ("MacTx", MakeBoundCallback (&NsTx, dataTx));
      auto ackTx = std::make_shared<NsTxSample> ();
      ackTx->path = k;
      ackTx->node = rb->GetId ();
      ackTx->data = false;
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
  srvColl->SetAttribute ("Name", StringValue ("클라이언트에 도착한 MP_ACK 프레임 (초당, 경로·링크별)"));
  Ptr<netsimulyzer::SeriesCollection> cliColl = CreateObject<netsimulyzer::SeriesCollection> (nsOrch);
  cliColl->SetAttribute ("Name", StringValue ("서버에 도착한 MP_ACK 프레임 (초당, 링크별)"));
  uint32_t cross = 0;
  for (uint32_t k = 0; k < n; ++k)
    {
      for (uint32_t j = 0; j < n; ++j)
        {
          std::ostringstream nm;
          nm << "P" << j << "용 MP_ACK (링크 P" << k << ")";
          g_ack.srvAckSeries[k][j] = NsMakeSeries (nsOrch, nm.str (),
                                                   j == k ? colors[k % 5] : crossColors[cross++ % 4]);
          srvColl->Add (g_ack.srvAckSeries[k][j]);
        }
      std::ostringstream o, c;
      o << "ACK 전용 패킷 (링크 P" << k << ")";
      g_ack.srvAckOnlySeries[k] = NsMakeSeries (nsOrch, o.str (), k == 0 ? netsimulyzer::DARK_BLUE_VALUE
                                                                         : netsimulyzer::DARK_RED_VALUE);
      srvColl->Add (g_ack.srvAckOnlySeries[k]);
      c << "서버 도착 MP_ACK (링크 P" << k << ")";
      g_ack.cliAckSeries[k] = NsMakeSeries (nsOrch, c.str (), colors[k % 5]);
      cliColl->Add (g_ack.cliAckSeries[k]);
    }
  cli->GetObject<Ipv4L3Protocol> ()->TraceConnectWithoutContext ("LocalDeliver", MakeCallback (&NsAckSrvRx));
  srv->GetObject<Ipv4L3Protocol> ()->TraceConnectWithoutContext ("LocalDeliver", MakeCallback (&NsAckCliRx));
  Simulator::Schedule (Seconds (netsimInterval), &NsAckFlush);
}

AnimationInterface *
NetAnimSetup (const std::string &animFile, bool animMeta, double start, double stop, Ptr<Node> cli,
              Ptr<Node> srv, const std::vector<PathLinks> &paths)
{
  AnimationInterface *anim = 0;
  anim = new AnimationInterface (animFile);
  anim->SetMaxPktsPerTraceFile (10000000);   // default 100,000 would roll over to a new file silently
  anim->EnablePacketMetadata (animMeta);
  anim->SetStartTime (Seconds (start));
  anim->SetStopTime (Seconds (stop));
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
  return anim;
}

void
VisualCleanup ()
{
  g_nsLog = 0;
  g_nsLinks.clear ();
  if (g_nsTx.is_open ())
    {
      g_nsTx.close ();
    }
}
