/* -*- Mode:C++; c-file-style:"gnu"; indent-tabs-mode:nil; -*- */
/*
 * Loss recovery: retransmitted packets, RTT estimate, loss detection timer
 * (issues #42-#44, #46, #47; see 3w-4w/docs/fix/).
 */

#include "ns3/test.h"
#include "ns3/packet.h"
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

class MpQuicRecoveryTestSuite : public TestSuite
{
public:
  MpQuicRecoveryTestSuite () : TestSuite ("mp-quic-recovery", UNIT)
  {
    AddTestCase (new RetransmittedPacketSizeTestCase (0), TestCase::QUICK);
    AddTestCase (new RetransmittedPacketSizeTestCase (1), TestCase::QUICK);
    AddTestCase (new RttEstimateTestCase<QuicCongestionOps> ("NewReno"), TestCase::QUICK);
    AddTestCase (new RttEstimateTestCase<MpQuicCongestionOps> ("OLIA"), TestCase::QUICK);
  }
};

static MpQuicRecoveryTestSuite g_mpQuicRecoveryTestSuite;
