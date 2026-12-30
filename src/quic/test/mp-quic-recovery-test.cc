/* -*- Mode:C++; c-file-style:"gnu"; indent-tabs-mode:nil; -*- */
/*
 * Loss recovery: retransmitted packets, RTT estimate, loss detection timer
 * (issues #42-#44, #46, #47, #67), OLIA window (#48, #61; see 3w-4w/docs/fix/).
 */

#include <cmath>

#include "ns3/test.h"
#include "ns3/packet.h"
#include "ns3/simulator.h"
#include "ns3/mp-quic-subflow.h"
#include "ns3/quic-congestion-ops.h"
#include "ns3/mp-quic-congestion-ops.h"
#include "ns3/quic-socket-base.h"
#include "ns3/quic-socket-tx-buffer.h"
#include "ns3/quic-socket-tx-pfifo-scheduler.h"
#include "ns3/quic-subheader.h"

using namespace ns3;

namespace {

Ptr<Packet>
StreamFrame (uint64_t streamId, uint64_t offset, uint32_t size)
{
  Ptr<Packet> p = Create<Packet> (size);
  p->AddHeader (QuicSubheader::CreateStreamSubHeader (streamId, offset, size, offset != 0, true));
  return p;
}

} // namespace

/// #44: what the socket appends to a packet (the ACK) must not come back with the retransmission.
class RetransmittedPacketSizeTestCase : public TestCase
{
public:
  RetransmittedPacketSizeTestCase (uint64_t streamId)
    : TestCase (streamId == 0 ? "Retransmission without old ACKs, stream 0" : "Retransmission without old ACKs"),
      m_streamId (streamId)
  {
  }

private:
  virtual void DoRun (void)
  {
    Ptr<QuicSocketTxBuffer> buf = CreateObject<QuicSocketTxBuffer> ();
    buf->SetScheduler (CreateObject<QuicSocketTxPFifoScheduler> ());
    buf->Add (StreamFrame (m_streamId, 0, 1000));
    const uint32_t size = buf->AppSize ();
    for (uint32_t n = 1; n <= 5; n++)
      {
        Ptr<Packet> p = m_streamId == 0 ? buf->NextStream0Sequence (SequenceNumber32 (n))
                                        : buf->NextSequence (1400, SequenceNumber32 (n), 0);
        NS_TEST_ASSERT_MSG_EQ (p->GetSize (), size, "size of transmission " << n);
        p->AddAtEnd (Create<Packet> (50));      // what SendDataPacket does with the ACK
        buf->ResetSentList (0, 0);              // mark it lost
        buf->Retransmission (SequenceNumber32 (n + 1), 0);
        NS_TEST_ASSERT_MSG_EQ (buf->AppSize (), size, "size waiting after loss " << n);
      }
  }

  uint64_t m_streamId;
};

/// Makes the protected RTT update callable.
template <class OPS>
class RttOps : public OPS
{
public:
  void Update (Ptr<QuicSocketState> tcb, Time rtt)
  {
    this->UpdateRtt (tcb, rtt, Seconds (0));
  }
};

/// #46: RFC 6298 weights 1/8 and 1/4, for NewReno and OLIA.
template <class OPS>
class RttEstimateTestCase : public TestCase
{
public:
  RttEstimateTestCase (std::string name) : TestCase ("SRTT and RTTVAR, " + name)
  {
  }

private:
  virtual void DoRun (void)
  {
    Ptr<QuicSocketState> tcb = CreateObject<QuicSocketState> ();
    RttOps<OPS> ops;
    const double sampleMs[] = {80, 80, 160, 40, 40};
    // var = 3/4 var + 1/4 |srtt - sample|, then srtt = 7/8 srtt + 1/8 sample
    const double srttMs[] = {80, 80, 90, 83.75, 78.28125};
    const double varMs[] = {40, 30, 42.5, 44.375, 44.21875};
    for (uint32_t i = 0; i < 5; i++)
      {
        ops.Update (tcb, MicroSeconds (1000 * sampleMs[i]));
        NS_TEST_ASSERT_MSG_EQ_TOL (tcb->m_smoothedRtt.GetSeconds () * 1000, srttMs[i], 1e-3, "SRTT after sample " << i);
        NS_TEST_ASSERT_MSG_EQ_TOL (tcb->m_rttVar.GetSeconds () * 1000, varMs[i], 1e-3, "RTTVAR after sample " << i);
      }
  }
};

/// Socket without a node that has one unacknowledged packet on path 0.
class TimerTestSocket : public QuicSocketBase
{
public:
  void Prepare (Time srtt, Time rttVar)
  {
    m_socketState = OPEN;
    Ptr<MpQuicSubFlow> s = CreateObject<MpQuicSubFlow> ();
    s->m_flowId = 0;
    s->m_subflowState = MpQuicSubFlow::Active;
    SubflowInsert (s);
    m_tcb = s->m_tcb;
    m_tcb->m_smoothedRtt = srtt;
    m_tcb->m_rttVar = rttVar;
    InitializeScheduling ();
    m_txBuffer->Add (StreamFrame (1, 0, 1000));
    m_txBuffer->NextSequence (1400, SequenceNumber32 (1), 0);
  }

  /// Time until the loss detection timer fires, for the given probe counts.
  double AlarmMs (uint32_t tlpCount, uint32_t rtoCount)
  {
    m_tcb->m_tlpCount = tlpCount;
    m_tcb->m_rtoCount = rtoCount;
    SetReTxTimeout (0);
    return (m_tcb->m_nextAlarmTrigger - Simulator::Now ()).GetSeconds () * 1000;
  }

  Ptr<QuicSocketState> m_tcb;
};

/// #47: TLP after 1.5 SRTT, RTO doubles every time.
class TimerDurationTestCase : public TestCase
{
public:
  TimerDurationTestCase () : TestCase ("Loss detection timer: TLP and RTO duration")
  {
  }

private:
  virtual void DoRun (void)
  {
    Ptr<TimerTestSocket> socket = CreateObject<TimerTestSocket> ();
    socket->Prepare (MilliSeconds (100), MilliSeconds (50));
    NS_TEST_ASSERT_MSG_EQ_TOL (socket->AlarmMs (0, 0), 150, 1e-3, "TLP = 1.5 SRTT");
    NS_TEST_ASSERT_MSG_EQ_TOL (socket->AlarmMs (1, 0), 150, 1e-3, "second TLP");
    double expected = 300;                                  // SRTT + 4 RTTVAR
    for (uint32_t n = 0; n < 8; n++, expected *= 2)
      {
        NS_TEST_ASSERT_MSG_EQ_TOL (socket->AlarmMs (2, n), expected, 1e-3, "RTO number " << n);
      }
    NS_TEST_ASSERT_MSG_EQ_TOL (socket->AlarmMs (2, 8), 60000, 1e-3, "at most 60 s");
    NS_TEST_ASSERT_MSG_EQ_TOL (socket->AlarmMs (2, 1000), 60000, 1e-3, "no overflow");
    socket->m_tcb->m_pathFailed = true;                     // another path carries the data (#75)
    NS_TEST_ASSERT_MSG_EQ_TOL (socket->AlarmMs (2, 8), 300, 1e-3, "probes of a failed path are not spread out");
    socket->m_tcb->m_pathFailed = false;
    NS_TEST_ASSERT_MSG_EQ_TOL (socket->m_tcb->m_kTimeReorderingFraction, 1.125, 1e-9, "9/8");
    Simulator::Destroy ();
  }
};

/// #92: the timers of a path without an RTT sample start from the initial RTT, not from 0.
class TimerWithoutSampleTestCase : public TestCase
{
public:
  TimerWithoutSampleTestCase () : TestCase ("Loss detection timer without an RTT sample")
  {
  }

private:
  virtual void DoRun (void)
  {
    Ptr<TimerTestSocket> socket = CreateObject<TimerTestSocket> ();
    socket->Prepare (Seconds (0), Seconds (0));
    NS_TEST_ASSERT_MSG_EQ (socket->m_tcb->m_kDefaultInitialRtt, MilliSeconds (333), "RFC 9002, section 6.2.2");
    NS_TEST_ASSERT_MSG_EQ_TOL (socket->AlarmMs (0, 0), 499.5, 1e-3, "TLP = 1.5 initial RTT");
    NS_TEST_ASSERT_MSG_EQ_TOL (socket->AlarmMs (2, 0), 999, 1e-3, "RTO = initial RTT + 4 x half of it");
    socket->m_tcb->m_smoothedRtt = MilliSeconds (40);       // first sample
    socket->m_tcb->m_rttVar = MilliSeconds (20);
    NS_TEST_ASSERT_MSG_EQ_TOL (socket->AlarmMs (0, 0), 60, 1e-3, "TLP = 1.5 SRTT");
    NS_TEST_ASSERT_MSG_EQ_TOL (socket->AlarmMs (2, 0), 200, 1e-3, "RTO, lower limit");
    Simulator::Destroy ();
  }
};

/// Socket without a node that has sent one frame of stream 0 on path 0, like a server that only receives.
class ReceiverTestSocket : public QuicSocketBase
{
public:
  void Prepare (Ptr<QuicCongestionOps> ops)
  {
    m_socketState = OPEN;
    m_quicCongestionControlLegacy = false;
    Ptr<MpQuicSubFlow> s = CreateObject<MpQuicSubFlow> ();
    s->m_flowId = 0;
    s->m_subflowState = MpQuicSubFlow::Active;
    SubflowInsert (s);
    m_tcb = s->m_tcb;
    InitializeScheduling ();
    SetCongestionControlAlgorithm (ops);
    m_txBuffer->Add (StreamFrame (0, 0, 10));
    m_txBuffer->NextStream0Sequence (SequenceNumber32 (1), 0);
  }

  void Ack (uint32_t largest)
  {
    std::vector<uint32_t> none;
    QuicSubheader ack = QuicSubheader::CreateMpAck (largest, 0, largest, none, none, 0);
    OnReceivedAckFrame (ack);
  }

  Ptr<QuicSocketState> m_tcb;
};

/// #97: an ACK that covers only stream 0 gives an RTT sample and leaves the window as it is.
class RttOfReceiverTestCase : public TestCase
{
public:
  RttOfReceiverTestCase () : TestCase ("RTT sample of a socket that only sends on stream 0")
  {
  }

private:
  virtual void DoRun (void)
  {
    m_socket = CreateObject<ReceiverTestSocket> ();
    m_socket->Prepare (CreateObject<MpQuicCongestionOps> ());
    m_cWnd = m_socket->m_tcb->m_cWnd.Get ();
    Simulator::Schedule (MilliSeconds (40), &RttOfReceiverTestCase::First, this);
    Simulator::Schedule (MilliSeconds (90), &RttOfReceiverTestCase::Repeated, this);
    Simulator::Run ();
    Simulator::Destroy ();
    m_socket = 0;
  }

  void First ()
  {
    m_socket->Ack (1);
    NS_TEST_ASSERT_MSG_EQ (m_socket->m_tcb->m_lastRtt.Get (), MilliSeconds (40), "last RTT");
    NS_TEST_ASSERT_MSG_EQ (m_socket->m_tcb->m_smoothedRtt, MilliSeconds (40), "SRTT of the first sample");
    NS_TEST_ASSERT_MSG_EQ (m_socket->m_tcb->m_rttVar, MilliSeconds (20), "RTTVAR of the first sample");
    NS_TEST_ASSERT_MSG_EQ (m_socket->m_tcb->m_cWnd.Get (), m_cWnd, "the window does not change");
  }

  void Repeated ()
  {
    m_socket->Ack (1);      // nothing new is acknowledged
    NS_TEST_ASSERT_MSG_EQ (m_socket->m_tcb->m_smoothedRtt, MilliSeconds (40), "no sample from a repeated ACK");
  }

  Ptr<ReceiverTestSocket> m_socket;
  uint32_t m_cWnd;
};

/// #43: a lost packet is found although the largest acknowledged number belongs to an ACK-only packet.
class LossByNumberTestCase : public TestCase
{
public:
  LossByNumberTestCase () : TestCase ("Loss detection when the largest acknowledged packet was ACK-only")
  {
  }

private:
  virtual void DoRun (void)
  {
    // data in packets 1, 2, 3; packets 4 to 7 were ACK-only; packet 2 is lost
    NS_TEST_ASSERT_MSG_EQ (Lost (3), 0, "3 - 2 is below the reordering threshold");
    NS_TEST_ASSERT_MSG_EQ (Lost (4), 0, "4 - 2 is below the reordering threshold");
    NS_TEST_ASSERT_MSG_EQ (Lost (5), 1, "5 - 2 reaches the reordering threshold");
    NS_TEST_ASSERT_MSG_EQ (Lost (7), 1, "7 - 2 is above the reordering threshold");
  }

  uint32_t Lost (uint32_t largest)
  {
    Ptr<QuicSocketTxBuffer> buf = CreateObject<QuicSocketTxBuffer> ();
    buf->SetScheduler (CreateObject<QuicSocketTxPFifoScheduler> ());
    for (uint32_t n = 1; n <= 3; n++)
      {
        buf->Add (StreamFrame (1, 1000 * (n - 1), 1000));
        buf->NextSequence (1400, SequenceNumber32 (n), 0);
      }
    // received: largest..3 and 1
    buf->OnAckUpdate (CreateObject<QuicSocketState> (), largest, std::vector<uint32_t> {1}, std::vector<uint32_t> {2}, 0);
    return buf->DetectLostPackets (0).size ();
  }
};

/// #67: the data of a failed path goes back to the queue; the probe on that path is only a copy.
class FailedPathTestCase : public TestCase
{
public:
  FailedPathTestCase () : TestCase ("Data of a failed path is sent on another path")
  {
  }

private:
  virtual void DoRun (void)
  {
    Ptr<QuicSocketTxBuffer> buf = CreateObject<QuicSocketTxBuffer> ();
    buf->SetScheduler (CreateObject<QuicSocketTxPFifoScheduler> ());
    buf->AddSentList (1);
    std::vector<uint32_t> frame;       // exact sizes, so that no packet is filled up with a part of the next frame
    for (uint32_t n = 1; n <= 3; n++)
      {
        buf->Add (StreamFrame (1, 1000 * (n - 1), 1000));
        frame.push_back (buf->NextSequence (1100, SequenceNumber32 (n), 0)->GetSize ());
      }
    const uint32_t size = buf->BytesInFlight (0);
    NS_TEST_ASSERT_MSG_EQ (buf->AppSize (), 0, "all sent on path 0");

    // path 0 fails: everything waits for another path
    buf->ResetSentList (0, 0);
    buf->Retransmission (SequenceNumber32 (4), 0);
    NS_TEST_ASSERT_MSG_EQ (buf->AppSize (), size, "all data is back in the queue");
    NS_TEST_ASSERT_MSG_EQ (buf->BytesInFlight (0), 0, "nothing is left on path 0");

    // the probe takes the first packet, a copy stays in the queue at the front
    Ptr<Packet> probe = buf->NextSequence (frame[0], SequenceNumber32 (4), 0);
    buf->KeepAsProbe (SequenceNumber32 (4), 0, true);
    NS_TEST_ASSERT_MSG_EQ (Offset (probe), 0, "the probe carries the oldest data");
    NS_TEST_ASSERT_MSG_EQ (buf->AppSize (), size, "the probe takes nothing out of the queue");
    for (uint32_t n = 0; n < 3; n++)
      {
        NS_TEST_ASSERT_MSG_EQ (Offset (buf->NextSequence (frame[n], SequenceNumber32 (n + 1), 1)), 1000 * n, "order on path 1");
      }
    NS_TEST_ASSERT_MSG_EQ (buf->AppSize (), 0, "all sent on path 1");

    // path 1 delivers everything: the probe alone does not keep the connection open
    NS_TEST_ASSERT_MSG_EQ (buf->SentListIsEmpty (), false, "path 1 waits for its ACK");
    buf->OnAckUpdate (CreateObject<QuicSocketState> (), 3, std::vector<uint32_t> (), std::vector<uint32_t> (), 1);
    NS_TEST_ASSERT_MSG_EQ (buf->SentListIsEmpty (), true, "only the probe is left");
    NS_TEST_ASSERT_MSG_EQ (buf->HasUnacked (0), true, "the probe keeps the timer of path 0 on");

    // more probes, now that the queue is empty: the older ones stay known, their ACK may still come (#75)
    for (uint32_t n = 5; n <= 9; n++)
      {
        NS_TEST_ASSERT_MSG_EQ (buf->RequeueProbeCopy (0), true, "the last probe is sent again");
        buf->DropProbes (0, 3);
        buf->NextSequence (frame[0], SequenceNumber32 (n), 0);
        buf->KeepAsProbe (SequenceNumber32 (n), 0, false);
        NS_TEST_ASSERT_MSG_EQ (buf->AppSize (), 0, "nothing but the probe is sent");
      }
    NS_TEST_ASSERT_MSG_EQ (buf->BytesInFlight (0), 4 * frame[0], "the last four probes are kept");

    // path 0 answers again, with the ACK of a probe that is not the last one
    std::vector<Ptr<QuicSocketTxItem> > acked =
      buf->OnAckUpdate (CreateObject<QuicSocketState> (), 6, std::vector<uint32_t> (), std::vector<uint32_t> (), 0);
    NS_TEST_ASSERT_MSG_EQ (acked.size (), 1, "the ACK of the probe is new");
    NS_TEST_ASSERT_MSG_EQ (acked[0]->m_packetNumber, SequenceNumber32 (6), "it gives an RTT sample");
    buf->DropProbes (0);
    NS_TEST_ASSERT_MSG_EQ (buf->HasUnacked (0), false, "nothing left on path 0");
    NS_TEST_ASSERT_MSG_EQ (buf->AppSize (), 0, "nothing is sent again");
  }

  uint32_t Offset (Ptr<Packet> p)
  {
    QuicSubheader sub;
    p->PeekHeader (sub);
    return sub.GetOffset ();
  }
};

/// Socket without a node that has two paths, for the OLIA coupling.
class OliaTestSocket : public QuicSocketBase
{
public:
  void AddPath (uint32_t cWnd, double rttMs, uint32_t bytesBetweenLosses)
  {
    Ptr<MpQuicSubFlow> s = CreateObject<MpQuicSubFlow> ();
    s->m_flowId = m_subflows.size ();
    s->m_subflowState = MpQuicSubFlow::Active;
    SubflowInsert (s);
    s->m_tcb->m_segmentSize = 1000;
    s->m_tcb->m_cWnd = cWnd;
    s->m_tcb->m_lastRtt = MicroSeconds (1000 * rttMs);
    s->m_tcb->m_bytesBeforeLost1 = bytesBetweenLosses;
  }

  double Alpha (uint8_t pathId)
  {
    return GetOliaAlpha (pathId);
  }

  double SumRate (uint8_t pathId)
  {
    return GetOliaSumRate (pathId);
  }

  double Rate (uint8_t pathId)
  {
    return m_subflows[pathId]->GetRate ();
  }

  Ptr<QuicSocketState> Tcb (uint8_t pathId)
  {
    return m_subflows[pathId]->m_tcb;
  }
};

/// #61: the best path with a small window gets +1/2, the path with the largest window -1/2, whatever their order.
class OliaAlphaTestCase : public TestCase
{
public:
  OliaAlphaTestCase () : TestCase ("OLIA: alpha of the best path and of the path with the largest window")
  {
  }

private:
  virtual void DoRun (void)
  {
    for (uint8_t good = 0; good < 2; good++)
      {
        Ptr<OliaTestSocket> s = CreateObject<OliaTestSocket> ();
        for (uint8_t i = 0; i < 2; i++)
          {
            s->AddPath (i == good ? 3000 : 300000, i == good ? 12 : 45, 100000);
          }
        NS_TEST_ASSERT_MSG_EQ (s->Alpha (good), 0.5, "best path is path " << (uint32_t) good);
        NS_TEST_ASSERT_MSG_EQ (s->Alpha (1 - good), -0.5, "largest window, best path is path " << (uint32_t) good);
      }

    // the best path has the largest window: nothing to move
    for (uint8_t good = 0; good < 2; good++)
      {
        Ptr<OliaTestSocket> s = CreateObject<OliaTestSocket> ();
        for (uint8_t i = 0; i < 2; i++)
          {
            s->AddPath (i == good ? 300000 : 3000, i == good ? 12 : 45, 100000);
          }
        NS_TEST_ASSERT_MSG_EQ (s->Alpha (0), 0.0, "path 0, best path " << (uint32_t) good << " is full");
        NS_TEST_ASSERT_MSG_EQ (s->Alpha (1), 0.0, "path 1, best path " << (uint32_t) good << " is full");
      }
  }
};

/// Makes the protected window update of OLIA callable.
class OliaOps : public MpQuicCongestionOps
{
public:
  void Ack (Ptr<QuicSocketState> tcb, double alpha, double sumRate)
  {
    Ptr<QuicSocketTxItem> item = Create<QuicSocketTxItem> ();
    item->m_packetNumber = SequenceNumber32 (10);
    item->m_packet = Create<Packet> (1000);
    OnPacketAckedCC (tcb, item, alpha, sumRate);
  }
};

/// #61: a negative alpha makes the window smaller, but not smaller than the minimum.
class OliaDecreaseTestCase : public TestCase
{
public:
  OliaDecreaseTestCase () : TestCase ("OLIA: the window follows the sign of the increase")
  {
  }

private:
  virtual void DoRun (void)
  {
    const double noCoupling = 1e9;        // sum of the rates so large that only alpha counts
    Ptr<QuicSocketState> tcb = CreateObject<QuicSocketState> ();
    tcb->m_segmentSize = 1000;
    tcb->m_kMinimumWindow = 2000;
    tcb->m_ssThresh = 2000;
    tcb->m_lastRtt = MilliSeconds (50);
    OliaOps ops;

    tcb->m_cWnd = 10000;
    ops.Ack (tcb, 0.5, noCoupling);
    NS_TEST_ASSERT_MSG_EQ_TOL (tcb->m_cWnd.Get (), 10050, 1, "alpha 0.5: 0.5 / 10 segments");
    tcb->m_cWnd = 10000;
    ops.Ack (tcb, -0.5, noCoupling);
    NS_TEST_ASSERT_MSG_EQ_TOL (tcb->m_cWnd.Get (), 9950, 1, "alpha -0.5: -0.5 / 10 segments");
    tcb->m_cWnd = 2100;
    ops.Ack (tcb, -0.5, noCoupling);
    NS_TEST_ASSERT_MSG_EQ (tcb->m_cWnd.Get (), 2000, "not below the minimum window");
  }
};

/// #48: increases and decreases below 1 byte per ACK add up.
class OliaSmallChangeTestCase : public TestCase
{
public:
  OliaSmallChangeTestCase () : TestCase ("OLIA: window changes below 1 byte per ACK add up")
  {
  }

private:
  virtual void DoRun (void)
  {
    Ptr<QuicSocketState> tcb = CreateObject<QuicSocketState> ();
    tcb->m_segmentSize = 1000;
    tcb->m_kMinimumWindow = 2000;
    tcb->m_ssThresh = 2000;
    tcb->m_lastRtt = MilliSeconds (100);
    OliaOps ops;

    // (10 segments / 0.1^2) / sumRate^2 * 1000 = 0.25 bytes per ACK
    const double sumRate = std::sqrt (1000.0 * 1000 / 0.25);
    tcb->m_cWnd = 10000;
    for (uint32_t i = 0; i < 400; i++)
      {
        ops.Ack (tcb, 0, sumRate);
      }
    NS_TEST_ASSERT_MSG_EQ_TOL (tcb->m_cWnd.Get (), 10100, 1, "400 ACKs x 0.25 bytes");

    // -0.0025 / 10 segments * 1000 = -0.25 bytes per ACK
    tcb->m_cWnd = 10999;
    for (uint32_t i = 0; i < 400; i++)
      {
        ops.Ack (tcb, -0.0025, 1e9);
      }
    NS_TEST_ASSERT_MSG_EQ_TOL (tcb->m_cWnd.Get (), 10899, 1, "400 ACKs x -0.25 bytes");
  }
};

/// #48: a path that does not answer takes no part in the coupling.
class OliaStalledPathTestCase : public TestCase
{
public:
  OliaStalledPathTestCase () : TestCase ("OLIA: a path that does not answer does not hold back the others")
  {
  }

private:
  virtual void DoRun (void)
  {
    Ptr<OliaTestSocket> s = CreateObject<OliaTestSocket> ();
    s->AddPath (3000, 12, 100000);
    s->AddPath (300000, 45, 100000);
    const double rate0 = s->Rate (0);
    const double rate1 = s->Rate (1);
    NS_TEST_ASSERT_MSG_EQ_TOL (s->SumRate (1), rate0 + rate1, 1e-6, "both paths answer");
    s->Tcb (0)->m_rtoCount = 1;
    NS_TEST_ASSERT_MSG_EQ_TOL (s->SumRate (1), rate1, 1e-6, "path 0 after an RTO");
    NS_TEST_ASSERT_MSG_EQ (s->Alpha (1), 0.0, "no traffic is moved to path 0 after an RTO");
    NS_TEST_ASSERT_MSG_EQ_TOL (s->SumRate (0), rate0 + rate1, 1e-6, "an ACK arrives on path 0: it counts");
    s->Tcb (0)->m_rtoCount = 0;
    s->Tcb (0)->m_pathFailed = true;
    NS_TEST_ASSERT_MSG_EQ_TOL (s->SumRate (1), rate1, 1e-6, "path 0 failed");
    NS_TEST_ASSERT_MSG_EQ (s->Alpha (1), 0.0, "no traffic is moved to failed path 0");
  }
};

class MpQuicRecoveryTestSuite : public TestSuite
{
public:
  MpQuicRecoveryTestSuite () : TestSuite ("mp-quic-recovery", UNIT)
  {
    AddTestCase (new RetransmittedPacketSizeTestCase (0), TestCase::QUICK);
    AddTestCase (new RetransmittedPacketSizeTestCase (1), TestCase::QUICK);
    AddTestCase (new RttEstimateTestCase<QuicCongestionOps> ("NewReno"), TestCase::QUICK);
    AddTestCase (new RttEstimateTestCase<MpQuicCongestionOps> ("OLIA"), TestCase::QUICK);
    AddTestCase (new TimerDurationTestCase, TestCase::QUICK);
    AddTestCase (new TimerWithoutSampleTestCase, TestCase::QUICK);
    AddTestCase (new RttOfReceiverTestCase, TestCase::QUICK);
    AddTestCase (new LossByNumberTestCase, TestCase::QUICK);
    AddTestCase (new FailedPathTestCase, TestCase::QUICK);
    AddTestCase (new OliaAlphaTestCase, TestCase::QUICK);
    AddTestCase (new OliaDecreaseTestCase, TestCase::QUICK);
    AddTestCase (new OliaSmallChangeTestCase, TestCase::QUICK);
    AddTestCase (new OliaStalledPathTestCase, TestCase::QUICK);
  }
};

static MpQuicRecoveryTestSuite g_mpQuicRecoveryTestSuite;
