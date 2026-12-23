/* -*- Mode:C++; c-file-style:"gnu"; indent-tabs-mode:nil; -*- */
#include "timeseries.h"
#include "link-state.h"
#include "visual.h"
#include "ns3/traffic-control-module.h"
#include <set>
// mpquic-bulk-send-application.h reuses bulk-send's include guard
#undef BULK_SEND_APPLICATION_H
#include "ns3/mpquic-bulk-send-application.h"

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
  static Ptr<MpQuicScheduler> QuicSocketBase::*Scheduler ()
  {
    return &QuicPeek::m_scheduler;
  }
  static Ptr<QuicL5Protocol> QuicSocketBase::*L5 ()
  {
    return &QuicPeek::m_quicl5;
  }
};

struct StreamPeek : public QuicStreamBase
{
  static Ptr<QuicStreamRxBuffer> QuicStreamBase::*RxBuffer ()
  {
    return &StreamPeek::m_rxBuffer;
  }
};

struct TsPath
{
  bool rttHooked = false;
  double srtt = -1;        // EWMA of RTT samples (ms), RFC 6298 gains
  double rttvar = 0;
  uint64_t retxBytes = 0;  // STREAM bytes sent again (offset below the highest sent)
  uint64_t retxFrames = 0;
  uint64_t retxPkts = 0;   // QUIC packets carrying at least one retransmitted STREAM frame
  uint64_t txPkts = 0;     // QUIC short-header packets sent (data, ACK-only, probes)
  uint64_t dropData = 0;   // link loss/cut drops, data direction (router B rx error model)
  uint64_t dropAck = 0;    // link loss/cut drops, ACK direction (router A rx error model)
  uint64_t qdropData = 0;  // queue drops at router A (queue disc FqCoDel + device queue), data direction
  uint64_t qdropAck = 0;   // queue drops at router B, ACK direction
  uint64_t lastTx = 0;     // FlowMonitor bytes at the previous sample (for per-interval rates)
  uint64_t lastRx = 0;
  uint64_t lastLoss = 0;   // dropData + qdropData at the previous sample
  uint64_t lastRetx = 0;   // retxPkts at the previous sample
  std::vector<Ptr<netsimulyzer::XYSeries> > ns;   // NetSimulyzer series of this path
};

struct TsState
{
  bool on = false;
  double interval = 0.1;
  double stop = 0;
  double next = 0;         // simulation time of the next sample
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
  const uint64_t *appRx = 0;                // bytes delivered to the server application
  Ptr<Node> srv;                            // server node: its QUIC sockets hold the receive buffer
  std::vector<Ptr<netsimulyzer::XYSeries> > nsBuf;   // send buffer, receive buffer, delivered to the application
  std::map<std::pair<uint32_t, uint32_t>, Time> sentAt;   // (path, packet number) of data packets on the way
  std::vector<double> delayMs;              // one-way delay of delivered data packets
};
static TsState g_ts;

struct TsEvent
{
  uint32_t k;
  double tApp;
  std::string label;
};
static std::vector<TsEvent> g_tsEvents;   // link events not written yet

// One chart (NetSimulyzer collection / NetAnim counter) per variable, P0 and P1 in each.
enum TsSeries
{
  TS_TX, TS_RX, TS_TX_RATE, TS_RX_RATE, TS_CWND, TS_INFLIGHT, TS_RTT, TS_SRTT_CODE, TS_SRTT_EWMA,
  TS_RETX_B, TS_RETX_N, TS_RETX_P, TS_DROP_DATA, TS_DROP_ACK, TS_QDROP_DATA, TS_QDROP_ACK, TS_TLP, TS_RTO, TS_ALARM,
  TS_STATE, TS_N
};
struct TsVarDef
{
  const char *title;   // chart title
  const char *shortName;
  bool step;           // counters and states are drawn as steps
};
static const TsVarDef g_tsVar[TS_N] = {
  {"경로별 송신 바이트 (데이터 방향, 누적, MB)", "송신 누적 MB", false},
  {"경로별 수신 바이트 (데이터 방향, 누적, MB)", "수신 누적 MB", false},
  {"경로별 구간 송신 속도 (데이터 방향, Mb/s)", "송신 속도 Mb/s", false},
  {"경로별 구간 수신 속도 (데이터 방향, Mb/s)", "수신 속도 Mb/s", false},
  {"경로별 혼잡 윈도 cwnd (KB)", "혼잡 윈도 KB", false},
  {"경로별 전송 중 바이트 in-flight (KB)", "전송 중 KB", false},
  {"경로별 RTT 표본 (ms)", "RTT 표본 ms", false},
  {"경로별 SRTT 코드 값 (ms, 정수 나눗셈 버그 포함)", "SRTT 코드 값 ms", false},
  {"경로별 SRTT 재계산 값 (RTT 표본의 EWMA, ms)", "SRTT EWMA ms", false},
  {"경로별 재전송 STREAM 바이트 (누적, KB)", "재전송 KB", true},
  {"경로별 재전송 STREAM 프레임 수 (누적)", "재전송 프레임", true},
  {"경로별 재전송 QUIC 패킷 수 (누적, 드롭 수와 비교용)", "재전송 패킷", true},
  {"경로별 링크 손실·단절 드롭, 데이터 방향 (패킷, 누적)", "링크 드롭 데이터", true},
  {"경로별 링크 손실·단절 드롭, ACK 방향 (패킷, 누적)", "링크 드롭 ACK", true},
  {"경로별 라우터 A 큐 드롭, 데이터 방향 (패킷, 누적)", "큐 드롭 데이터", true},
  {"경로별 라우터 B 큐 드롭, ACK 방향 (패킷, 누적)", "큐 드롭 ACK", true},
  {"경로별 TLP 횟수", "TLP 횟수", true},
  {"경로별 RTO 횟수", "RTO 횟수", true},
  {"경로별 손실 감지 타이머 동작 여부 (1 = 동작 중)", "손실 타이머 동작", true},
  {"경로별 서브플로우 상태 (0 Validating, 1 Active, 2 Closing, 3 Closed)", "서브플로우 상태", true}};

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

static void
TsQueueDiscDrop (uint32_t k, bool data, Ptr<const QueueDiscItem>)
{
  if (k < g_ts.p.size ())
    {
      (data ? g_ts.p[k].qdropData : g_ts.p[k].qdropAck)++;
    }
}

static void
TsDevQueueDrop (uint32_t k, bool data, Ptr<const Packet>)
{
  if (k < g_ts.p.size ())
    {
      (data ? g_ts.p[k].qdropData : g_ts.p[k].qdropAck)++;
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
  tp.txPkts++;
  bool retxInPkt = false;
  bool hasData = false;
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
          hasData = true;
          uint64_t &hi = g_ts.maxOffset[sub.GetStreamId ()];
          uint64_t start = sub.GetOffset ();
          if (start < hi)
            {
              tp.retxBytes += std::min (hi, start + len) - start;
              tp.retxFrames++;
              retxInPkt = true;
            }
          hi = std::max (hi, start + len);
        }
      if (len > c->GetSize ())
        {
          break;
        }
      c->RemoveAtStart (len);
    }
  if (retxInPkt)
    {
      tp.retxPkts++;
    }
  if (hasData)
    {
      g_ts.sentAt[std::make_pair (iface - 1, qh.GetPacketNumber ().GetValue ())] = Simulator::Now ();
    }
}

// Server IPv4 "LocalDeliver" (after reassembly, packet starts at the UDP header).
static void
TsServerRx (const Ipv4Header &ip, Ptr<const Packet> p, uint32_t iface)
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
  auto it = g_ts.sentAt.find (std::make_pair (iface - 1, qh.GetPacketNumber ().GetValue ()));
  if (it != g_ts.sentAt.end ())
    {
      g_ts.delayMs.push_back ((Simulator::Now () - it->second).GetSeconds () * 1000.0);
      g_ts.sentAt.erase (it);
    }
}

// Connects the RTT trace of every path as soon as its subflow exists (checked every 1 ms until
// all paths are connected), so that no RTT sample of the first bin is missed.
static void
TsHook ()
{
  if (!g_ts.sock && g_ts.app)
    {
      Ptr<MpquicBulkSendApplication> a = DynamicCast<MpquicBulkSendApplication> (g_ts.app);
      if (a)
        {
          g_ts.sock = DynamicCast<QuicSocketBase> (a->GetSocket ());
        }
    }
  bool all = false;
  if (g_ts.sock)
    {
      std::vector<Ptr<MpQuicSubFlow> > &sf = (*g_ts.sock).*QuicPeek::Subflows ();
      for (uint32_t k = 0; k < g_ts.p.size () && k < sf.size (); ++k)
        {
          if (!g_ts.p[k].rttHooked)
            {
              sf[k]->m_tcb->TraceConnectWithoutContext ("RTT", MakeBoundCallback (&TsRtt, k));
              g_ts.p[k].rttHooked = true;
            }
        }
      all = sf.size () >= g_ts.p.size ();
    }
  if (!all && Simulator::Now ().GetSeconds () + 0.001 < g_ts.stop)
    {
      Simulator::Schedule (MilliSeconds (1), &TsHook);
    }
}

void
TimeseriesEvent (uint32_t k, double tApp, const std::string &label)
{
  g_tsEvents.push_back ({k, tApp, label});
}

// Labels of path k with event time before tApp, joined with ';'. An event at the edge of two bins
// belongs to the later one: it acts on the link from there on.
static std::string
TsTakeEvents (uint32_t k, double tApp)
{
  std::string out;
  for (std::vector<TsEvent>::iterator i = g_tsEvents.begin (); i != g_tsEvents.end ();)
    {
      if (i->k == k && i->tApp < tApp - 1e-6)
        {
          out += (out.empty () ? "" : ";") + i->label;
          i = g_tsEvents.erase (i);
        }
      else
        {
          ++i;
        }
    }
  return out;
}

// Bytes that reached the server but wait for missing earlier data (reordering buffers of all streams).
static uint64_t
TsRecvBuffer ()
{
  // The connection socket is a clone made by QuicL4Protocol, unknown to PacketSink.
  ObjectVectorValue bindings;
  g_ts.srv->GetObject<QuicL4Protocol> ()->GetAttribute ("SocketList", bindings);
  std::set<Ptr<QuicSocketBase> > socks;
  for (ObjectVectorValue::Iterator i = bindings.Begin (); i != bindings.End (); ++i)
    {
      PointerValue p;
      i->second->GetAttribute ("QuicSocketBase", p);
      socks.insert (p.Get<QuicSocketBase> ());       // one binding per path may share the socket
    }
  uint64_t sum = 0;
  for (const Ptr<QuicSocketBase> &q : socks)
    {
      if (!q || !((*q).*QuicPeek::L5 ()))
        {
          continue;
        }
      for (const std::pair<const uint64_t, uint64_t> &m : g_ts.maxOffset)     // every stream that carried data
        {
          Ptr<QuicStreamBase> st = ((*q).*QuicPeek::L5 ())->SearchStream (m.first);
          if (st)
            {
              sum += ((*st).*StreamPeek::RxBuffer ())->Size ();
            }
        }
    }
  return sum;
}

static void
TsSample ()
{
  double now = Simulator::Now ().GetSeconds ();
  double tApp = now - g_commStart;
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
  uint64_t txAll = 0;      // sent in this bin on all paths
  for (uint32_t k = 0; k < g_ts.p.size (); ++k)
    {
      txAll += tx[k] - g_ts.p[k].lastTx;
    }
  if (g_ts.sock)
    {
      std::vector<Ptr<MpQuicSubFlow> > &sf = (*g_ts.sock).*QuicPeek::Subflows ();
      Ptr<QuicSocketTxBuffer> txb = (*g_ts.sock).*QuicPeek::TxBuffer ();
      Ptr<MpQuicScheduler> sch = (*g_ts.sock).*QuicPeek::Scheduler ();
      IntegerValue schedType;
      sch->GetAttribute ("SchedulerType", schedType);
      const bool fixedRatio = schedType.Get () == MpQuicScheduler::FIXED_RATIO;
      const uint64_t sendBuffer = txb->AppSize ();    // not sent yet or waiting to be sent again
      const uint64_t recvBuffer = TsRecvBuffer ();
      if (!g_ts.nsBuf.empty ())
        {
          g_ts.nsBuf[0]->Append (now, sendBuffer / 1e6);
          g_ts.nsBuf[1]->Append (now, recvBuffer / 1e6);
          g_ts.nsBuf[2]->Append (now, *g_ts.appRx / 1e6);
        }
      for (uint32_t k = 0; k < g_ts.p.size () && k < sf.size (); ++k)
        {
          TsPath &tp = g_ts.p[k];
          Ptr<QuicSocketState> tcb = sf[k]->m_tcb;
          double cwnd = tcb->m_cWnd.Get ();
          // The tx buffer gets the sent list of path k only when the subflow becomes Active
          // (QuicSocketTxBuffer::AddSentList); reading it earlier indexes past the end
          // (crashed ho_mbb_emul, where P1 validates late). Until then in-flight is 0.
          bool hasSentList = sf[k]->m_subflowState.Get () == MpQuicSubFlow::Active;
          double inflight = hasSentList ? txb->BytesInFlight (k) : 0;
          double rtt = tcb->m_lastRtt.Get ().GetSeconds () * 1000.0;
          double srttCode = tcb->m_smoothedRtt.GetSeconds () * 1000.0;
          bool alarm = tcb->m_lossDetectionAlarm.IsRunning ();
          int state = static_cast<int> (sf[k]->m_subflowState.Get ());
          const uint64_t txBin = tx[k] - tp.lastTx, rxBin = rx[k] - tp.lastRx;
          const uint64_t loss = tp.dropData + tp.qdropData;
          double txRate = txBin * 8.0 / g_ts.interval / 1e6;
          double rxRate = rxBin * 8.0 / g_ts.interval / 1e6;
          // Layer A columns; empty = no value (no RTT sample yet, no target, nothing sent in the bin)
          g_ts.out << tApp << "," << k << "," << txBin << "," << rxBin << "," << rxRate << ",";
          if (tp.srtt >= 0)
            {
              g_ts.out << tp.srtt;
            }
          g_ts.out << "," << cwnd << "," << inflight << "," << loss - tp.lastLoss << ","
                   << tp.retxPkts - tp.lastRetx << "," << state << ",";
          if (fixedRatio)
            {
              g_ts.out << sch->GetTargetShare (k);
            }
          g_ts.out << ",";
          if (txAll > 0)
            {
              g_ts.out << static_cast<double> (txBin) / txAll;
            }
          g_ts.out << "," << TsTakeEvents (k, tApp);
          // diagnosis columns
          g_ts.out << "," << tcb->m_ssThresh.Get () << "," << rtt << "," << srttCode << ","
                   << tcb->m_rttVar.GetSeconds () * 1000.0 << "," << tp.rttvar << ","
                   << static_cast<int> (tcb->m_congState.Get ()) << "," << tcb->m_tlpCount << ","
                   << tcb->m_rtoCount << "," << (alarm ? 1 : 0) << "," << unsigned (tcb->m_alarmType) << ","
                   << txRate << "," << tx[k] << "," << rx[k] << "," << *g_ts.appRx << "," << tp.txPkts << ","
                   << tp.retxPkts << "," << tp.retxFrames << "," << tp.retxBytes << "," << tp.dropData << ","
                   << tp.dropAck << "," << tp.qdropData << "," << tp.qdropAck << ","
                   << (fixedRatio ? sch->GetRatioAssigned (k) : 0) << "," << sendBuffer << "," << recvBuffer << "\n";
          tp.lastTx = tx[k];
          tp.lastRx = rx[k];
          tp.lastLoss = loss;
          tp.lastRetx = tp.retxPkts;
          double v[TS_N];
          v[TS_TX] = tx[k] / 1e6;
          v[TS_RX] = rx[k] / 1e6;
          v[TS_TX_RATE] = txRate;
          v[TS_RX_RATE] = rxRate;
          v[TS_CWND] = cwnd / 1000.0;
          v[TS_INFLIGHT] = inflight / 1000.0;
          v[TS_RTT] = rtt;
          v[TS_SRTT_CODE] = srttCode;
          v[TS_SRTT_EWMA] = tp.srtt < 0 ? 0 : tp.srtt;
          v[TS_RETX_B] = tp.retxBytes / 1000.0;
          v[TS_RETX_N] = tp.retxFrames;
          v[TS_RETX_P] = tp.retxPkts;
          v[TS_DROP_DATA] = tp.dropData;
          v[TS_DROP_ACK] = tp.dropAck;
          v[TS_QDROP_DATA] = tp.qdropData;
          v[TS_QDROP_ACK] = tp.qdropAck;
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
  g_ts.next = now + g_ts.interval;
  if (now + g_ts.interval <= g_ts.stop + 1e-9)
    {
      Simulator::Schedule (Seconds (g_ts.interval), &TsSample);
    }
}

void
TimeseriesSetup (const std::string &outPrefix, double tsInterval, double commStart, double stopTime,
                 Ptr<Application> sourceApp, FlowMonitorHelper *flowmon, Ptr<FlowMonitor> monitor,
                 const std::vector<PathLinks> *paths, Ptr<Node> cli, Ptr<Node> srv, const uint64_t *appRxBytes,
                 Ptr<netsimulyzer::Orchestrator> nsOrch,
                 AnimationInterface *anim)
{
  const uint32_t n = paths->size ();
  g_ts.on = true;
  g_ts.interval = tsInterval;
  g_ts.stop = stopTime;
  g_ts.app = sourceApp;
  g_ts.srv = srv;
  g_ts.fm = flowmon;
  g_ts.mon = monitor;
  g_ts.paths = paths;
  g_ts.appRx = appRxBytes;
  g_ts.p.assign (n, TsPath ());
  g_ts.out.open ((outPrefix + "/timeseries.csv").c_str ());
  g_ts.out << std::setprecision (9);
  g_ts.out << "time_s,path_id,tx_bytes,rx_bytes,inst_thr_mbps,srtt_ms,cwnd_bytes,inflight_bytes,"
              "loss_pkts,retrans_pkts,subflow_state,target_ratio,actual_ratio,trigger_event,"
              "ssthresh_bytes,rtt_last_ms,srtt_code_ms,rttvar_code_ms,rttvar_ms,cong_state,tlp_count,"
              "rto_count,alarm_running,alarm_type,tx_rate_mbps,tx_bytes_total,rx_bytes_total,"
              "app_rx_bytes_total,tx_pkts_total,retrans_pkts_total,retrans_frames_total,"
              "retrans_bytes_total,drop_data_pkts_total,drop_ack_pkts_total,qdrop_data_pkts_total,"
              "qdrop_ack_pkts_total,sched_pkts_total,send_buffer_bytes,recv_buffer_bytes\n";
  for (uint32_t k = 0; k < n; ++k)
    {
      (*paths)[k].neck.Get (1)->TraceConnectWithoutContext ("PhyRxDrop", MakeBoundCallback (&TsDrop, k, true));
      (*paths)[k].neck.Get (0)->TraceConnectWithoutContext ("PhyRxDrop", MakeBoundCallback (&TsDrop, k, false));
      // Queue drops: root queue disc (FqCoDel, installed by Ipv4AddressHelper) and the device
      // queue below it, at router A (data direction) and router B (ACK direction).
      for (uint32_t side = 0; side < 2; ++side)
        {
          Ptr<NetDevice> dev = (*paths)[k].neck.Get (side);
          bool data = (side == 0);
          Ptr<TrafficControlLayer> tc = dev->GetNode ()->GetObject<TrafficControlLayer> ();
          Ptr<QueueDisc> qd = tc ? tc->GetRootQueueDiscOnDevice (dev) : 0;
          if (qd)
            {
              qd->TraceConnectWithoutContext ("Drop", MakeBoundCallback (&TsQueueDiscDrop, k, data));
            }
          Ptr<PointToPointNetDevice> p2p = DynamicCast<PointToPointNetDevice> (dev);
          p2p->GetQueue ()->TraceConnectWithoutContext ("Drop", MakeBoundCallback (&TsDevQueueDrop, k, data));
        }
    }
  cli->GetObject<Ipv4L3Protocol> ()->TraceConnectWithoutContext ("SendOutgoing", MakeCallback (&TsClientTx));
  srv->GetObject<Ipv4L3Protocol> ()->TraceConnectWithoutContext ("LocalDeliver", MakeCallback (&TsServerRx));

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
      // Where the data is (whole connection, not per path): left at the client, waiting at the
      // server behind missing data, delivered to the server application. The second chart shows
      // the receive buffer alone on its own scale.
      const std::pair<const char *, netsimulyzer::Color3Value> buf[3] = {
        {"송신 버퍼 (클라이언트)", netsimulyzer::ORANGE_VALUE},
        {"수신 버퍼 (서버, 순서 대기)", netsimulyzer::PURPLE_VALUE},
        {"앱이 받음 (서버, 누적)", netsimulyzer::GREEN_VALUE}};
      Ptr<netsimulyzer::SeriesCollection> where = CreateObject<netsimulyzer::SeriesCollection> (nsOrch);
      where->SetAttribute ("Name", StringValue ("데이터 위치: 송신 버퍼, 수신 버퍼, 앱 (MB)"));
      for (uint32_t j = 0; j < 3; ++j)
        {
          Ptr<netsimulyzer::XYSeries> xs = NsMakeSeries (nsOrch, buf[j].first, buf[j].second);
          PointerValue y;
          xs->GetAttribute ("YAxis", y);
          y.Get<netsimulyzer::ValueAxis> ()->SetAttribute ("Name", StringValue ("MB"));
          where->Add (xs);
          g_ts.nsBuf.push_back (xs);
        }
      Ptr<netsimulyzer::SeriesCollection> waiting = CreateObject<netsimulyzer::SeriesCollection> (nsOrch);
      waiting->SetAttribute ("Name", StringValue ("수신 버퍼: 앞 데이터를 기다리는 양 (서버, MB)"));
      waiting->Add (g_ts.nsBuf[1]);
      Ptr<netsimulyzer::SeriesCollection> cmp = CreateObject<netsimulyzer::SeriesCollection> (nsOrch);
      cmp->SetAttribute ("Name", StringValue ("경로별 SRTT 비교: 코드 값과 EWMA (ms)"));
      for (uint32_t k = 0; k < n; ++k)
        {
          cmp->Add (g_ts.p[k].ns[TS_SRTT_CODE]);
          cmp->Add (g_ts.p[k].ns[TS_SRTT_EWMA]);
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
  g_ts.next = commStart + tsInterval;
  Simulator::Schedule (Seconds (commStart), &TsHook);
  Simulator::Schedule (Seconds (commStart + tsInterval), &TsSample);
}

// Simulator::Stop is scheduled at the stop time before the last sample, so Run returns first.
void
TimeseriesLastSample ()
{
  if (g_ts.on && std::fabs (Simulator::Now ().GetSeconds () - g_ts.next) < 1e-6)
    {
      TsSample ();
    }
}

double
TimeseriesDelayPct (double pct)
{
  std::vector<double> &d = g_ts.delayMs;
  if (d.empty ())
    {
      return -1;
    }
  std::sort (d.begin (), d.end ());
  size_t rank = static_cast<size_t> (std::ceil (pct / 100.0 * d.size ()));
  return d[std::min (std::max<size_t> (rank, 1), d.size ()) - 1];
}

void
TimeseriesClose ()
{
  if (g_ts.on)
    {
      g_ts.out.close ();
      g_ts.sock = 0;
      g_ts.app = 0;
      g_ts.srv = 0;
      g_ts.mon = 0;
      g_ts.anim = 0;
    }
}
