/* -*- Mode:C++; c-file-style:"gnu"; indent-tabs-mode:nil; -*- */
/*
 * The schedulers and the traces must use path ids, not positions in the list of active paths
 * (issue #51). The two differ as soon as a path other than the last one is not active.
 */

#include <map>
#include <vector>

#include "ns3/test.h"
#include "ns3/integer.h"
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

  void AddData (uint32_t size)
  {
    Ptr<Packet> p = Create<Packet> (size);
    p->AddHeader (QuicSubheader::CreateStreamSubHeader (1, 0, size, false, true));
    InitializeScheduling ();
    m_txBuffer->Add (p);
  }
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
    AddTestCase (new PathIdTraceTestCase, TestCase::QUICK);
  }
};

static MpQuicPathIdTestSuite g_mpQuicPathIdTestSuite;
