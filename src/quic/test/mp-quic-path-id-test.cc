/* -*- Mode:C++; c-file-style:"gnu"; indent-tabs-mode:nil; -*- */
/*
 * The schedulers and the traces must use path ids, not positions in the list of active paths
 * (issue #51). The two differ as soon as a path other than the last one is not active.
 * Closing a path with PATH_ABANDON (issue #75). The loss timer of a path that carries only MAX_DATA (issue #80).
 */

#include <map>
#include <vector>

#include "ns3/test.h"
#include "ns3/integer.h"
#include "ns3/boolean.h"
#include "ns3/uinteger.h"
#include "ns3/simulator.h"
#include "ns3/string.h"
#include "ns3/mp-quic-scheduler.h"
#include "ns3/mp-quic-subflow.h"
#include "ns3/quic-socket-base.h"
#include "ns3/quic-subheader.h"

using namespace ns3;

namespace {

/// Socket without a node: paths are added directly.
class PathIdTestSocket : public QuicSocketBase
{
public:
  Ptr<MpQuicSubFlow> AddTestPath (uint8_t pathId, MpQuicSubFlow::SubflowStates_t state, Time rtt)
  {
    Ptr<MpQuicSubFlow> s = CreateObject<MpQuicSubFlow> ();
    s->m_flowId = pathId;
    s->m_subflowState = state;
    SubflowInsert (s);
    m_txBuffer->AddSentList (pathId);
    s->m_tcb->m_cWnd = 100000;
    s->m_tcb->m_lastRtt = rtt;
    return s;
  }

  void SetPathWindow (uint8_t pathId, uint32_t cwnd)
  {
    m_subflows[pathId]->m_tcb->m_cWnd = cwnd;
  }

  void AddData (uint32_t size)
  {
    Ptr<Packet> p = Create<Packet> (size);
    p->AddHeader (QuicSubheader::CreateStreamSubHeader (1, 0, size, false, true));
    InitializeScheduling ();
    m_txBuffer->Add (p);
  }
};

/// Two paths of an open connection; path 0 has two unacknowledged packets.
class AbandonTestSocket : public PathIdTestSocket
{
public:
  void Prepare (uint8_t nPaths)
  {
    m_socketState = OPEN;
    m_connected = true;
    for (uint8_t k = 0; k < nPaths; k++)
      {
        AddTestPath (k, MpQuicSubFlow::Active, MilliSeconds (10 + k));
      }
    AddData (2000);
    m_txBuffer->NextSequence (1000, SequenceNumber32 (1), 0);
    m_txBuffer->NextSequence (1400, SequenceNumber32 (2), 0);
    SetReTxTimeout (0);
  }

  /// ACK of the packets first..last of a path
  void ReceiveAck (uint8_t pathId, uint32_t first, uint32_t last)
  {
    std::vector<uint32_t> gaps, blocks;
    if (first > 1)
      {
        gaps.push_back (first - 1);
        blocks.push_back (0);
      }
    QuicSubheader sub = QuicSubheader::CreateMpAck (last, 0, last, gaps, blocks, pathId);
    OnReceivedAckFrame (sub);
  }

  void ReceiveAbandon (uint8_t pathId)
  {
    QuicSubheader sub = QuicSubheader::CreatePathAbandon (pathId, 0);
    OnReceivedFrame (sub);
  }

  MpQuicSubFlow::SubflowStates_t State (uint8_t pathId) { return m_subflows[pathId]->m_subflowState; }
  Ptr<QuicSocketState> Tcb (uint8_t pathId) { return m_subflows[pathId]->m_tcb; }
  Ptr<QuicSocketTxBuffer> Buffer () { return m_txBuffer; }
  uint8_t Control () { return ControlPath (); }
  void AfterSend (uint8_t pathId, bool streamZero) { SetReTxTimeoutAfterSend (pathId, streamZero); }
  uint8_t AckOn (uint8_t pathId) { return AckPath (pathId); }
  Time Pto () { return GetPathClosePto (); }
  void Move (uint8_t pathId) { MoveDataOfClosingPath (pathId); }
  void Finish (uint8_t pathId) { FinishPathClose (pathId); }
};

} // namespace

/// Path 0 is not active: nothing may be assigned to it, and the best remaining path must be chosen by its id.
class PathIdSchedulerTestCase : public TestCase
{
public:
  PathIdSchedulerTestCase (MpQuicScheduler::SchedulerType_t type, std::string name)
    : TestCase ("Scheduler " + name + " with path 0 inactive"), m_type (type)
  {
  }

private:
  virtual void DoRun (void)
  {
    std::vector<double> share = Shares (1);
    NS_TEST_ASSERT_MSG_EQ (share.size (), 2, "one entry per path id up to the last active path");
    NS_TEST_ASSERT_MSG_EQ (share[0], 0, "inactive path 0 gets nothing");
    NS_TEST_ASSERT_MSG_GT (share[1], 0, "path 1 is the only active path");

    share = Shares (2);
    NS_TEST_ASSERT_MSG_EQ (share.size (), 3, "one entry per path id up to the last active path");
    NS_TEST_ASSERT_MSG_EQ (share[0], 0, "inactive path 0 gets nothing");
    NS_TEST_ASSERT_MSG_GT (share[1] + share[2], 0, "an active path is chosen");
    if (m_type == MpQuicScheduler::MIN_RTT || m_type == MpQuicScheduler::MIN_RTT_MULTI)
      {
        NS_TEST_ASSERT_MSG_GT (share[2], 0, "path 2 has the lowest RTT");
      }
  }

  /// Path 0 closed, paths 1..last active; path 2 is faster than path 1.
  std::vector<double> Shares (uint8_t last)
  {
    Ptr<PathIdTestSocket> socket = CreateObject<PathIdTestSocket> ();
    socket->AddTestPath (0, MpQuicSubFlow::Closed, MilliSeconds (1));
    socket->AddTestPath (1, MpQuicSubFlow::Active, MilliSeconds (50));
    if (last == 2)
      {
        socket->AddTestPath (2, MpQuicSubFlow::Active, MilliSeconds (10));
      }
    socket->AddData (50000);
    Ptr<MpQuicScheduler> scheduler = CreateObject<MpQuicScheduler> ();
    scheduler->SetAttribute ("SchedulerType", IntegerValue (m_type));
    scheduler->SetAttribute ("TargetRatio", StringValue ("20:40:40"));
    scheduler->SetSocket (socket);
    std::vector<double> share = scheduler->GetNextPathIdToUse ();
    scheduler->PeekabooReward (last, Seconds (0));     // ACK on an active path
    scheduler->PeekabooReward (0, Seconds (0));        // late ACK on the inactive path
    return share;
  }

  MpQuicScheduler::SchedulerType_t m_type;
};

/// Per-path traces carry the path id; the "...1" sources show path 1 only.
class PathIdTraceTestCase : public TestCase
{
public:
  PathIdTraceTestCase () : TestCase ("Trace sources per path")
  {
  }

private:
  virtual void DoRun (void)
  {
    Ptr<PathIdTestSocket> socket = CreateObject<PathIdTestSocket> ();
    socket->TraceConnectWithoutContext ("CongestionWindow", MakeCallback (&PathIdTraceTestCase::Cwnd0, this));
    socket->TraceConnectWithoutContext ("CongestionWindow1", MakeCallback (&PathIdTraceTestCase::Cwnd1, this));
    socket->TraceConnectWithoutContext ("PathCongestionWindow", MakeCallback (&PathIdTraceTestCase::PathCwnd, this));
    socket->TraceConnectWithoutContext ("PathSlowStartThreshold", MakeCallback (&PathIdTraceTestCase::PathSsThresh, this));
    socket->TraceConnectWithoutContext ("PathRtt", MakeCallback (&PathIdTraceTestCase::PathRtt, this));
    for (uint8_t k = 0; k < 3; k++)
      {
        Ptr<MpQuicSubFlow> s = socket->AddTestPath (k, MpQuicSubFlow::Active, MilliSeconds (10 + k));
        s->m_tcb->m_cWnd = 1000 + k;
        s->m_tcb->m_ssThresh = 2000 + k;
      }
    NS_TEST_ASSERT_MSG_EQ (m_cwnd0, 1000, "CongestionWindow is path 0");
    NS_TEST_ASSERT_MSG_EQ (m_cwnd1, 1001, "CongestionWindow1 is path 1, not the last path");
    for (uint8_t k = 0; k < 3; k++)
      {
        NS_TEST_ASSERT_MSG_EQ (m_pathCwnd[k], 1000u + k, "congestion window of path " << (int) k);
        NS_TEST_ASSERT_MSG_EQ (m_pathSsThresh[k], 2000u + k, "slow start threshold of path " << (int) k);
        NS_TEST_ASSERT_MSG_EQ (m_pathRtt[k], MilliSeconds (10 + k), "RTT of path " << (int) k);
      }
  }

  void Cwnd0 (uint32_t, uint32_t v) { m_cwnd0 = v; }
  void Cwnd1 (uint32_t, uint32_t v) { m_cwnd1 = v; }
  void PathCwnd (uint8_t k, uint32_t, uint32_t v) { m_pathCwnd[k] = v; }
  void PathSsThresh (uint8_t k, uint32_t, uint32_t v) { m_pathSsThresh[k] = v; }
  void PathRtt (uint8_t k, Time, Time v) { m_pathRtt[k] = v; }

  uint32_t m_cwnd0 = 0;
  uint32_t m_cwnd1 = 0;
  std::map<uint8_t, uint32_t> m_pathCwnd;
  std::map<uint8_t, uint32_t> m_pathSsThresh;
  std::map<uint8_t, Time> m_pathRtt;
};

/// #75, #81: a closed path carries nothing new, what is in flight may still arrive, and the peer is told.
class PathAbandonTestCase : public TestCase
{
public:
  PathAbandonTestCase () : TestCase ("PATH_ABANDON: closing a path on both sides")
  {
  }

private:
  virtual void DoRun (void)
  {
    // the side that closes the path
    Ptr<AbandonTestSocket> s = CreateObject<AbandonTestSocket> ();
    s->Prepare (2);
    NS_TEST_ASSERT_MSG_EQ (s->Buffer ()->AppSize (), 0, "all data is in flight on path 0");
    s->AbandonPath (0);
    NS_TEST_ASSERT_MSG_EQ (s->State (0), MpQuicSubFlow::Closeing, "waits for the PATH_ABANDON of the peer");
    NS_TEST_ASSERT_MSG_EQ (s->Buffer ()->HasUnacked (0), true, "the data in flight can still arrive");
    NS_TEST_ASSERT_MSG_LT (s->Buffer ()->AppSize (), 10, "only the PATH_ABANDON waits");
    NS_TEST_ASSERT_MSG_EQ (s->Buffer ()->GetNumFrameStream0InBuffer (), 1, "one PATH_ABANDON to send");
    NS_TEST_ASSERT_MSG_EQ (s->Tcb (0)->m_lossDetectionAlarm.IsRunning (), false, "timer of path 0 is off");
    NS_TEST_ASSERT_MSG_EQ (s->GetActiveSubflows ().size (), 1, "the scheduler sees one path");
    NS_TEST_ASSERT_MSG_EQ ((uint32_t) s->GetActiveSubflows ()[0]->m_flowId, 1, "it is path 1");
    s->ReceiveAbandon (0);
    NS_TEST_ASSERT_MSG_EQ (s->State (0), MpQuicSubFlow::Closeing, "the state is kept for 3 PTOs");
    NS_TEST_ASSERT_MSG_EQ (s->Buffer ()->GetNumFrameStream0InBuffer (), 1, "no second PATH_ABANDON");
    s->Finish (0);
    NS_TEST_ASSERT_MSG_EQ (s->State (0), MpQuicSubFlow::Closed, "closed for good");
    NS_TEST_ASSERT_MSG_EQ (s->Buffer ()->HasUnacked (0), false, "no data left on path 0");
    NS_TEST_ASSERT_MSG_GT (s->Buffer ()->AppSize (), 2000, "what was never acknowledged is lost");

    // the peer
    Ptr<AbandonTestSocket> r = CreateObject<AbandonTestSocket> ();
    r->Prepare (2);
    r->ReceiveAbandon (0);
    NS_TEST_ASSERT_MSG_EQ (r->State (0), MpQuicSubFlow::Closeing, "late packets of path 0 can still be acknowledged");
    NS_TEST_ASSERT_MSG_EQ ((uint32_t) r->AckOn (0), 1, "their ACK goes out on path 1");
    NS_TEST_ASSERT_MSG_EQ ((uint32_t) r->AckOn (1), 1, "as the ACK of path 1");
    NS_TEST_ASSERT_MSG_EQ (r->Buffer ()->GetNumFrameStream0InBuffer (), 1, "answers with a PATH_ABANDON");

    // the only path cannot be closed
    Ptr<AbandonTestSocket> o = CreateObject<AbandonTestSocket> ();
    o->Prepare (1);
    o->AbandonPath (0);
    NS_TEST_ASSERT_MSG_EQ (o->State (0), MpQuicSubFlow::Active, "the only path stays open");
    Simulator::Destroy ();
  }
};

/// #81: data in flight on a path that is being closed.
class PathDrainTestCase : public TestCase
{
public:
  PathDrainTestCase () : TestCase ("PATH_ABANDON: data in flight")
  {
  }

private:
  virtual void DoRun (void)
  {
    // everything arrives: nothing is sent again
    Ptr<AbandonTestSocket> a = CreateObject<AbandonTestSocket> ();
    a->Prepare (2);
    const uint32_t cWnd = a->Tcb (0)->m_cWnd;
    a->AbandonPath (0);
    const uint32_t frame = a->Buffer ()->AppSize ();       // the PATH_ABANDON
    a->ReceiveAck (0, 1, 2);
    NS_TEST_ASSERT_MSG_EQ (a->Buffer ()->HasUnacked (0), false, "both packets have arrived");
    NS_TEST_ASSERT_MSG_EQ (a->Buffer ()->AppSize (), frame, "nothing is sent again");
    a->Move (0);
    NS_TEST_ASSERT_MSG_EQ (a->Buffer ()->AppSize (), frame, "nor after one PTO");
    NS_TEST_ASSERT_MSG_EQ (a->Tcb (0)->m_cWnd, cWnd, "no congestion control on a path that is being closed");
    NS_TEST_ASSERT_MSG_EQ (a->Tcb (0)->m_lossDetectionAlarm.IsRunning (), false, "and no timer");

    // packet 1 is missing: it alone is sent again after one PTO
    Ptr<AbandonTestSocket> b = CreateObject<AbandonTestSocket> ();
    b->Prepare (2);
    const uint32_t first = 1000;
    b->AbandonPath (0);
    b->ReceiveAck (0, 2, 2);
    NS_TEST_ASSERT_MSG_EQ (b->Buffer ()->HasUnacked (0), true, "packet 1 can still arrive");
    NS_TEST_ASSERT_MSG_EQ (b->Buffer ()->AppSize (), frame, "one missing packet is no loss yet");
    b->Move (0);
    NS_TEST_ASSERT_MSG_EQ (b->Buffer ()->HasUnacked (0), false, "it does not wait longer");
    const uint32_t waiting = b->Buffer ()->AppSize ();
    NS_TEST_ASSERT_MSG_GT (waiting, frame, "its data goes to path 1");
    NS_TEST_ASSERT_MSG_LT (waiting, frame + first + 1, "and nothing else");
    NS_TEST_ASSERT_MSG_EQ (b->Buffer ()->SentListIsEmpty (), true, "packet 2 does not keep the connection open");
    b->ReceiveAck (0, 1, 2);
    NS_TEST_ASSERT_MSG_EQ (b->Buffer ()->AppSize (), waiting, "a later ACK of path 0 changes nothing");

    // the reordering threshold shows the loss at once
    Ptr<AbandonTestSocket> c = CreateObject<AbandonTestSocket> ();
    c->Prepare (2);
    c->AbandonPath (0);
    c->ReceiveAck (0, 10, 10);                    // an ACK-only packet, number 10
    NS_TEST_ASSERT_MSG_EQ (c->Buffer ()->HasUnacked (0), false, "both packets are lost");
    NS_TEST_ASSERT_MSG_GT (c->Buffer ()->AppSize (), 2000, "their data goes to path 1 without waiting");

    // PTO: the largest one of the paths, without paths that are closed
    Ptr<AbandonTestSocket> d = CreateObject<AbandonTestSocket> ();
    d->Prepare (3);
    for (uint8_t k = 0; k < 3; k++)
      {
        d->Tcb (k)->m_smoothedRtt = MilliSeconds (100 * (k + 1));
        d->Tcb (k)->m_rttVar = MilliSeconds (10);
        d->Tcb (k)->m_maxAckDelay = MilliSeconds (25);
      }
    NS_TEST_ASSERT_MSG_EQ (d->Pto (), MilliSeconds (365), "SRTT + 4 RTTVAR + delay of the ACK of path 2");
    d->AbandonPath (2);
    NS_TEST_ASSERT_MSG_EQ (d->Pto (), MilliSeconds (365), "path 2 still counts");
    d->Finish (2);
    NS_TEST_ASSERT_MSG_EQ (d->Pto (), MilliSeconds (265), "path 2 is closed");
    Simulator::Destroy ();
  }
};

/// #75: MAX_DATA, PATH_ABANDON and CONNECTION_CLOSE go out on a path that works.
class ControlPathTestCase : public TestCase
{
public:
  ControlPathTestCase () : TestCase ("Control frames use a path that works")
  {
  }

private:
  virtual void DoRun (void)
  {
    Ptr<AbandonTestSocket> s = CreateObject<AbandonTestSocket> ();
    s->Prepare (2);
    NS_TEST_ASSERT_MSG_EQ ((uint32_t) s->Control (), 0, "path 0 works");
    s->Tcb (0)->m_pathFailed = true;
    NS_TEST_ASSERT_MSG_EQ ((uint32_t) s->Control (), 1, "path 0 does not answer");
    s->Tcb (0)->m_pathFailed = false;
    s->AbandonPath (0);
    NS_TEST_ASSERT_MSG_EQ ((uint32_t) s->Control (), 1, "path 0 is closed");
    s->Finish (0);                       // nothing of path 0 is in flight any more

    // the packet is tracked on the path that sends it
    s->Buffer ()->NextStream0Sequence (SequenceNumber32 (1), 1);
    NS_TEST_ASSERT_MSG_EQ (s->Buffer ()->HasUnacked (1), true, "waits for its ACK on path 1");
    NS_TEST_ASSERT_MSG_EQ (s->Buffer ()->HasUnacked (0), false, "not on path 0");
    Simulator::Destroy ();
  }
};

/// #80: MAX_DATA does not restart a running loss timer, data does.
class StreamZeroTimerTestCase : public TestCase
{
public:
  StreamZeroTimerTestCase () : TestCase ("Loss timer of a path that carries only MAX_DATA")
  {
  }

private:
  virtual void DoRun (void)
  {
    m_socket = CreateObject<AbandonTestSocket> ();
    m_socket->Prepare (2);                        // the timer of path 0 starts at 0 s
    m_first = m_socket->Tcb (0)->m_nextAlarmTrigger;
    Simulator::Schedule (MicroSeconds (100), &StreamZeroTimerTestCase::Check, this);
    Simulator::Stop (MicroSeconds (200));
    Simulator::Run ();
    Simulator::Destroy ();
  }

  void Check ()
  {
    Ptr<QuicSocketState> tcb = m_socket->Tcb (0);
    m_socket->AfterSend (0, true);
    NS_TEST_ASSERT_MSG_EQ (tcb->m_nextAlarmTrigger, m_first, "stream 0 leaves the running timer as it is");
    NS_TEST_ASSERT_MSG_EQ (tcb->m_lossDetectionAlarm.IsRunning (), true, "it still runs");
    m_socket->AfterSend (0, false);
    NS_TEST_ASSERT_MSG_EQ (tcb->m_nextAlarmTrigger, m_first + MicroSeconds (100), "data restarts it");

    tcb->m_lossDetectionAlarm.Cancel ();
    m_socket->AfterSend (0, true);
    NS_TEST_ASSERT_MSG_EQ (tcb->m_lossDetectionAlarm.IsRunning (), true, "stream 0 starts a timer that is off");

    // a timer of the handshake does nothing once the connection is open: it has to be replaced
    tcb->m_alarmType = 0;
    m_socket->AfterSend (0, true);
    NS_TEST_ASSERT_MSG_NE ((uint32_t) tcb->m_alarmType, 0, "the handshake timer is replaced");
  }

  Ptr<AbandonTestSocket> m_socket;
  Time m_first;
};

/// #90: window of the fast path below one packet
class PacketWindowTestCase : public TestCase
{
public:
  PacketWindowTestCase () : TestCase ("Fast path with less than one packet of window") {}

private:
  /// Path chosen if the fast path 0 has one packet minus `missing` bytes left and path 1 is empty
  int Choice (MpQuicScheduler::SchedulerType_t type, bool full, int missing, uint32_t lambda = 1)
  {
    Ptr<PathIdTestSocket> socket = CreateObject<PathIdTestSocket> ();
    socket->AddTestPath (0, MpQuicSubFlow::Active, MilliSeconds (10))->m_tcb->m_cWnd = socket->GetSegSize () - missing;
    socket->AddTestPath (1, MpQuicSubFlow::Active, MilliSeconds (40));
    socket->AddData (50000);
    Ptr<MpQuicScheduler> scheduler = CreateObject<MpQuicScheduler> ();
    scheduler->SetAttribute ("SchedulerType", IntegerValue (type));
    scheduler->SetAttribute ("FullPacketWindow", BooleanValue (full));
    scheduler->SetAttribute ("BlestLambda", UintegerValue (lambda));
    scheduler->SetAttribute ("BlestVar", UintegerValue (0));
    scheduler->SetSocket (socket);
    if (type == MpQuicScheduler::PEEKABOO)
      {
        socket->SetPathWindow (0, 100000);
        scheduler->GetNextPathIdToUse ();     // the state of one path is created per call
        socket->SetPathWindow (0, socket->GetSegSize () - missing);
      }
    std::vector<double> share = scheduler->GetNextPathIdToUse ();
    return share[0] > 0 ? 0 : 1;
  }

  virtual void DoRun (void)
  {
    const MpQuicScheduler::SchedulerType_t types[] = {MpQuicScheduler::MIN_RTT, MpQuicScheduler::BLEST,
                                                      MpQuicScheduler::ECF, MpQuicScheduler::PEEKABOO};
    for (auto type : types)
      {
        NS_TEST_ASSERT_MSG_EQ (Choice (type, false, 1), 0, "upstream: one byte is enough, type " << type);
        NS_TEST_ASSERT_MSG_EQ (Choice (type, true, 1), 1, "one byte less than a packet: other path, type " << type);
        NS_TEST_ASSERT_MSG_EQ (Choice (type, true, 0), 0, "exactly one packet: fast path, type " << type);
      }
    NS_TEST_ASSERT_MSG_EQ (Choice (MpQuicScheduler::BLEST, true, 1, 200), 0,
                           "BLEST with lambda 200 does not send on the slow path either way");
  }
};

class MpQuicPathIdTestSuite : public TestSuite
{
public:
  MpQuicPathIdTestSuite () : TestSuite ("mp-quic-path-id", UNIT)
  {
    AddTestCase (new PathIdSchedulerTestCase (MpQuicScheduler::ROUND_ROBIN, "RR"), TestCase::QUICK);
    AddTestCase (new PathIdSchedulerTestCase (MpQuicScheduler::MIN_RTT, "MinRTT"), TestCase::QUICK);
    AddTestCase (new PathIdSchedulerTestCase (MpQuicScheduler::BLEST, "BLEST"), TestCase::QUICK);
    AddTestCase (new PathIdSchedulerTestCase (MpQuicScheduler::ECF, "ECF"), TestCase::QUICK);
    AddTestCase (new PathIdSchedulerTestCase (MpQuicScheduler::PEEKABOO, "Peekaboo"), TestCase::QUICK);
    AddTestCase (new PathIdSchedulerTestCase (MpQuicScheduler::EAT, "EAT"), TestCase::QUICK);
    AddTestCase (new PathIdSchedulerTestCase (MpQuicScheduler::MIN_RTT_MULTI, "MinRTT-multi"), TestCase::QUICK);
    AddTestCase (new PathIdSchedulerTestCase (MpQuicScheduler::FIXED_RATIO, "FixedRatio"), TestCase::QUICK);
    AddTestCase (new PacketWindowTestCase, TestCase::QUICK);
    AddTestCase (new PathIdTraceTestCase, TestCase::QUICK);
    AddTestCase (new PathAbandonTestCase, TestCase::QUICK);
    AddTestCase (new PathDrainTestCase, TestCase::QUICK);
    AddTestCase (new ControlPathTestCase, TestCase::QUICK);
    AddTestCase (new StreamZeroTimerTestCase, TestCase::QUICK);
  }
};

static MpQuicPathIdTestSuite g_mpQuicPathIdTestSuite;
