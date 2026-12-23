/* -*- Mode:C++; c-file-style:"gnu"; indent-tabs-mode:nil; -*- */
/*
 * Loss recovery: retransmitted packets, RTT estimate, loss detection timer
 * (issues #42-#44, #46, #47; see 3w-4w/docs/fix/).
 */

#include "ns3/test.h"
#include "ns3/packet.h"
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

class MpQuicRecoveryTestSuite : public TestSuite
{
public:
  MpQuicRecoveryTestSuite () : TestSuite ("mp-quic-recovery", UNIT)
  {
    AddTestCase (new RetransmittedPacketSizeTestCase (0), TestCase::QUICK);
    AddTestCase (new RetransmittedPacketSizeTestCase (1), TestCase::QUICK);
  }
};

static MpQuicRecoveryTestSuite g_mpQuicRecoveryTestSuite;
