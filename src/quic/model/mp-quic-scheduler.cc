/* -*- Mode:C++; c-file-style:"gnu"; indent-tabs-mode:nil; -*- */
/*
 * Copyright (c) 2022 Pan Lab, Department of Computer Science, University of Victoria
 *
 * This program is free software; you can redistribute it and/or modify
 * it under the terms of the GNU General Public License version 2 as
 * published by the Free Software Foundation;
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program; if not, write to the Free Software
 * Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  USA
 *
 * Authors: Shengjie Shu <shengjies@uvic.ca>
 */


#include <cmath>
#include "ns3/object.h"
#include "ns3/log.h"
#include "ns3/uinteger.h"
#include "ns3/boolean.h"
#include "ns3/double.h"
#include "ns3/trace-source-accessor.h"
#include "ns3/nstime.h"
#include "quic-stream.h"
#include "ns3/node.h"
#include "ns3/string.h"

#include <algorithm>
#include <iostream>
#include <iomanip>
#include <iterator>
#include <vector>
#include <bitset>
#include <numeric>
#include <cmath>
#include <sstream>

#include "mp-quic-scheduler.h"
#include "ns3/random-variable-stream.h"


using Eigen::MatrixXd;
using Eigen::VectorXd;

namespace ns3 {

NS_LOG_COMPONENT_DEFINE ("MpQuicScheduler");

NS_OBJECT_ENSURE_REGISTERED (MpQuicScheduler);


TypeId
MpQuicScheduler::GetTypeId (void)
{
  static TypeId tid = TypeId ("ns3::MpQuicScheduler")
    .SetParent<Object> ()
    .SetGroupName ("Internet")
    .AddAttribute ("SchedulerType",
                   "define the type of the scheduler",
                   IntegerValue (MIN_RTT),
                   MakeIntegerAccessor (&MpQuicScheduler::m_schedulerType),
                   MakeIntegerChecker<int16_t> ())
    .AddAttribute ("MabRate",
                   "define the rate of the MAB scheduler",
                   UintegerValue (100),
                   MakeUintegerAccessor (&MpQuicScheduler::m_rate),
                   MakeUintegerChecker<uint32_t> ())
    .AddAttribute ("BlestLambda",
                   "define the lambda of the BLEST",
                   UintegerValue (1000),
                   MakeUintegerAccessor (&MpQuicScheduler::m_lambda),
                   MakeUintegerChecker<uint16_t> ())
    .AddAttribute ("BlestVar",
                   "define the lambda of the BLEST",
                   UintegerValue (100),
                   MakeUintegerAccessor (&MpQuicScheduler::m_bVar),
                   MakeUintegerChecker<uint16_t> ())
    .AddAttribute ("Select",
                   "string of select",
                   UintegerValue (0),
                   MakeUintegerAccessor (&MpQuicScheduler::m_select),
                   MakeUintegerChecker<uint16_t> ())            
    .AddAttribute ("TargetRatio",
                   "FIXED_RATIO: target share of new data packets per path, e.g. 70:30",
                   StringValue ("50:50"),
                   MakeStringAccessor (&MpQuicScheduler::SetTargetRatio, &MpQuicScheduler::GetTargetRatio),
                   MakeStringChecker ())
    .AddAttribute ("FullPacketWindow",
                   "MIN_RTT, BLEST, ECF, PEEKABOO: the fast path is usable only if its window has room for a full packet; "
                   "false = any byte left (upstream), although the socket then sends nothing",
                   BooleanValue (false),
                   MakeBooleanAccessor (&MpQuicScheduler::m_fullPacketWindow),
                   MakeBooleanChecker ())
     
  ;
  return tid;
}

MpQuicScheduler::MpQuicScheduler ()
  : Object (),
  m_socket(0),
  m_lastUsedPathId(0),
  m_select(0)
{
  NS_LOG_FUNCTION_NOARGS ();
  m_lastUpdateRounds = 1;
  m_e = 0;
}

MpQuicScheduler::~MpQuicScheduler ()
{
  NS_LOG_FUNCTION_NOARGS ();
}



std::vector<double> 
MpQuicScheduler::GetNextPathIdToUse()
{
  m_subflows = m_socket->GetActiveSubflows();
  std::vector<double> tosend(m_subflows.size(), 0.0);
  if (m_subflows.empty())
  {
    tosend.push_back(1.0);
    return tosend;
  }
  switch (m_schedulerType)
  {
    case ROUND_ROBIN:
      tosend = RoundRobin();
      break;

    case MIN_RTT:
      tosend = MinRtt();
      break;
    
    case BLEST:
      tosend = Blest();
      break;

    case ECF:
      tosend = Ecf();
      break;

    case PEEKABOO:
      tosend = Peekaboo();
      break;

    case EAT:
      tosend = Eat();
      break;

    case MIN_RTT_MULTI:
      tosend = MinRttMulti();
      break;

    case FIXED_RATIO:
      tosend = FixedRatio();
      break;

    default:
      tosend = RoundRobin();
      break;
      
  }

  // The schedulers work on positions in m_subflows (active paths only); the socket needs path ids.
  std::vector<double> byPathId;
  for (uint8_t i = 0; i < m_subflows.size (); i++)
    {
      if (byPathId.size () <= PathId (i))
        {
          byPathId.resize (PathId (i) + 1, 0.0);
        }
      byPathId[PathId (i)] = tosend[i];
    }
  return byPathId;
}

uint8_t
MpQuicScheduler::PathId (uint8_t i) const
{
  return m_subflows[i]->m_flowId;
}

bool
MpQuicScheduler::HasWindow (uint8_t i) const
{
  return m_socket->AvailableWindow (PathId (i)) >= (m_fullPacketWindow ? m_socket->GetSegSize () : 1);
}

std::vector<double>
MpQuicScheduler::RoundRobin()
{
  std::vector<double> tosend(m_subflows.size(), 0.0);
  if (m_subflows.size() <= 1){
    m_lastUsedPathId = 0;
    tosend[m_lastUsedPathId] = 1.0;
    return tosend;
  }

  m_lastUsedPathId = (m_lastUsedPathId + 1) % m_subflows.size();

  tosend[m_lastUsedPathId] = 1.0;
  return tosend;
}

std::vector<double>
MpQuicScheduler::MinRtt()
{
  NS_LOG_FUNCTION (this);
  std::vector<double> tosend(m_subflows.size(), 0.0);

  if (m_subflows.size() <= 1){
    m_lastUsedPathId = 0;
    tosend[m_lastUsedPathId] = 1.0;
    return tosend;
  }

  if (m_subflows[1]->m_tcb->m_lastRtt.Get().GetSeconds() == 0) {
    m_lastUsedPathId = 1;
    tosend[m_lastUsedPathId] = 1.0;
    return tosend;
  }

  Time rttS;
  Time rttF;
  uint8_t fastPathId = 1;
  uint8_t slowPathId = 0;

  if (m_subflows[0]->m_tcb->m_lastRtt >= m_subflows[1]->m_tcb->m_lastRtt){
    rttS = m_subflows[0]->m_tcb->m_lastRtt;
    rttF = m_subflows[1]->m_tcb->m_lastRtt;
    slowPathId = 0;
    fastPathId = 1;
  } else {
    rttS = m_subflows[1]->m_tcb->m_lastRtt;
    rttF = m_subflows[0]->m_tcb->m_lastRtt;
    slowPathId = 1;
    fastPathId = 0;
  }

  if (HasWindow (fastPathId)){
    m_lastUsedPathId = fastPathId;
  }else {
    m_lastUsedPathId = slowPathId;
  }

  tosend[m_lastUsedPathId] = 1.0;
  return tosend;
}

void
MpQuicScheduler::SetSocket(Ptr<QuicSocketBase> sock)
{
  NS_LOG_FUNCTION (this);
  m_socket = sock;
}


std::vector<double>
MpQuicScheduler::Blest() //only allow two subflows
{
  NS_LOG_FUNCTION (this);
  std::vector<double> tosend(m_subflows.size(), 0.0);

  if (m_subflows.size() <= 1){
    m_lastUsedPathId = 0;
    tosend[m_lastUsedPathId] = 1.0;
    return tosend;
  }

  if (m_subflows[1]->m_tcb->m_lastRtt.Get().GetSeconds() == 0) {
    m_lastUsedPathId = 1;
    tosend[m_lastUsedPathId] = 1.0;
    return tosend;
  }
  
  Time rttS;
  Time rttF;
  uint8_t fastPathId = 1;
  uint8_t slowPathId = 0;
  uint32_t mss = m_socket->GetSegSize();

  if (m_subflows[0]->m_tcb->m_lastRtt > m_subflows[1]->m_tcb->m_lastRtt){
    rttS = m_subflows[0]->m_tcb->m_lastRtt;
    rttF = m_subflows[1]->m_tcb->m_lastRtt;
    slowPathId = 0;
    fastPathId = 1;
  } else {
    rttS = m_subflows[1]->m_tcb->m_lastRtt;
    rttF = m_subflows[0]->m_tcb->m_lastRtt;
    slowPathId = 1;
    fastPathId = 0;
  }

  if (HasWindow (fastPathId)){
    m_lastUsedPathId = fastPathId;
  } else {
    double_t rtts = rttS.GetSeconds()/rttF.GetSeconds();
    double_t cwndF = m_subflows[fastPathId]->m_tcb->m_cWnd/mss;
    double_t X = mss * (cwndF + (rtts-1)/2) * rtts;
    double_t comp = m_socket->GetTxAvailable() - (m_socket->BytesInFlight(PathId (slowPathId))+mss);
    m_lambda = m_lambda + m_bVar;
    if(X * m_lambda > comp) { //not send on slow path
      m_lastUsedPathId = fastPathId;
    } else {
      m_lastUsedPathId = slowPathId;
    }
  }
  
  tosend[m_lastUsedPathId] = 1.0;
  return tosend;
}


std::vector<double>
MpQuicScheduler::Ecf() //only allow two subflows
{
  NS_LOG_FUNCTION (this);
  std::vector<double> tosend(m_subflows.size(), 0.0);
  if (m_subflows.size() <= 1){
    m_lastUsedPathId = 0;
    tosend[m_lastUsedPathId] = 1.0;
    return tosend;
  }

  if (m_subflows[1]->m_tcb->m_lastRtt.Get().GetSeconds() == 0) {
    m_lastUsedPathId = (m_lastUsedPathId + 1) % m_subflows.size();
    tosend[m_lastUsedPathId] = 1.0;
    return tosend;
  } 
  
  
  Time rttS;
  Time rttF;
  uint8_t fastPathId = 1;
  uint8_t slowPathId = 0;

  if (m_subflows[0]->m_tcb->m_lastRtt > m_subflows[1]->m_tcb->m_lastRtt){
    rttS = m_subflows[0]->m_tcb->m_lastRtt;
    rttF = m_subflows[1]->m_tcb->m_lastRtt;
    slowPathId = 0;
    fastPathId = 1;
  } else {
    rttS = m_subflows[1]->m_tcb->m_lastRtt;
    rttF = m_subflows[0]->m_tcb->m_lastRtt;
    slowPathId = 1;
    fastPathId = 0;
  }

  if (HasWindow (fastPathId)){
    m_lastUsedPathId = fastPathId;
  }else {
    uint32_t k = m_socket->GetBytesInBuffer();
    double n = 1 + k/m_subflows[fastPathId]->m_tcb->m_cWnd.Get();
    double delta = max(m_subflows[fastPathId]->m_tcb->m_rttVar.GetSeconds(),m_subflows[slowPathId]->m_tcb->m_rttVar.GetSeconds());
    if (n*rttF.GetSeconds() < (1+m_waiting*1)*(rttS.GetSeconds()+delta)){
      if (k/m_subflows[slowPathId]->m_tcb->m_cWnd.Get() * rttS.GetSeconds() >= 2*rttF.GetSeconds()+delta){
        m_waiting = 1;
        m_lastUsedPathId = fastPathId;
        tosend[m_lastUsedPathId] = 1.0;
        return tosend;
      } else {
        m_lastUsedPathId = slowPathId;
      }
    } else {
      m_waiting = 0;
      m_lastUsedPathId = slowPathId;
    }
  }  

  tosend[m_lastUsedPathId] = 1.0;
  return tosend;
}

/*
 * Lab schedulers (IDs 5, 6).
 *
 * RTT input: the upstream QuicSocketState::m_smoothedRtt / m_rttVar update uses integer
 * division (7 / 8 * srtt + 1 / 8 * sample == 0), so it alternates between the last sample and 0.
 * The existing schedulers therefore use m_lastRtt; here we keep our own EWMA of m_lastRtt
 * (alpha = 1/8, RFC 6298), updated whenever a new sample value is observed.
 *
 * Index convention (all schedulers): index i and the returned vector are positions in m_subflows
 * (active subflows). Socket calls and state kept between calls use PathId (i), because positions
 * shift when a path becomes inactive. GetNextPathIdToUse converts the result to path ids.
 */
double
MpQuicScheduler::PathSrtt (uint8_t i)
{
  const uint8_t id = PathId (i);
  if (m_schedSrtt.size () <= id)
    {
      m_schedSrtt.resize (id + 1, 0.0);
      m_schedLastSample.resize (id + 1, 0.0);
    }
  double sample = m_subflows[i]->m_tcb->m_lastRtt.Get ().GetSeconds ();
  if (sample <= 0)
    {
      return m_schedSrtt[id];
    }
  if (sample != m_schedLastSample[id])
    {
      m_schedSrtt[id] = (m_schedSrtt[id] == 0) ? sample : 0.875 * m_schedSrtt[id] + 0.125 * sample;
      m_schedLastSample[id] = sample;
    }
  return m_schedSrtt[id];
}

/*
 * MinRTT-multi: N-path lowest-RTT-first.
 * Port of ns-3 MPTCP MpTcpSchedulerFastestRTT::FindFastestSubflowWithFreeWindow (Coudron et al.)
 * and Linux MPTCP default scheduler get_available_subflow(): among paths whose congestion
 * window has room, pick the one with the lowest smoothed RTT. A path without an RTT sample
 * is preferred (srtt 0 == lowest, as in Linux), so new paths get probed. If no path has room,
 * nothing can be sent now; return the lowest-RTT path (SendPendingData sends 0 bytes).
 * No penalisation / opportunistic retransmission (not expressible in this scheduler API).
 */
std::vector<double>
MpQuicScheduler::MinRttMulti ()
{
  NS_LOG_FUNCTION (this);
  std::vector<double> tosend (m_subflows.size (), 0.0);
  if (m_subflows.size () <= 1)
    {
      m_lastUsedPathId = 0;
      tosend[0] = 1.0;
      return tosend;
    }

  int best = -1, bestAny = 0;
  double bestRtt = 0, bestAnyRtt = -1;
  // a path is usable only if its cwnd has room for one more segment (Linux out-of-tree MPTCP:
  // mptcp_is_temp_unavailable, in_flight >= cwnd). Before this fix the test was AvailableWindow == 0, so a path
  // with 1..MSS-1 bytes left was picked, SendPendingData sent nothing (silly-window check) and the next path
  // stayed idle although it had room.
  const uint32_t mss = m_socket->GetSegSize ();
  for (uint8_t i = 0; i < m_subflows.size (); i++)
    {
      double rtt = PathSrtt (i);
      if (bestAnyRtt < 0 || rtt < bestAnyRtt)
        {
          bestAnyRtt = rtt;
          bestAny = i;
        }
      if (m_socket->AvailableWindow (PathId (i)) < mss)
        {
          continue;
        }
      if (best < 0 || rtt < bestRtt)
        {
          best = i;
          bestRtt = rtt;
        }
    }
  m_lastUsedPathId = (best >= 0) ? best : bestAny;
  NS_LOG_INFO ("MinRTT-multi path " << (int) m_lastUsedPathId << " srtt " << PathSrtt (m_lastUsedPathId)
                                     << (best < 0 ? " (no free cwnd)" : ""));
  tosend[m_lastUsedPathId] = 1.0;
  return tosend;
}

/*
 * EAT = OTIAS (Yang, Wang, Amer, "Out-of-order Transmission for In-order Arrival Scheduling
 * for Multipath TCP", AINA Workshops 2014, Fig. 3, Eq. (1)-(3)), in packets (MSS units):
 *   CanSend_j   = Cwnd_j - Outstanding_j                                  (1)
 *   RTTsWait_j  = floor( (NotYetSent_j - CanSend_j) / Cwnd_j )            (2)  (clamped at 0)
 *   T_j         = (RTTsWait_j + 0.5) * SRTT_j                             (3)
 * Every packet i is scheduled, one MSS at a time, to the subflow with the smallest T_j, including
 * subflows whose cwnd is currently full; it is then sent when that subflow's cwnd opens.
 *
 * Approximation for this MPQUIC code base (scheduler-only, "variant B"):
 * the send buffer is one shared FIFO, there are no per-subflow NotYetSent queues. On every call
 * the backlog (m_txBuffer AppSize) is therefore assigned virtually, packet by packet, with Eq.(1)-(3)
 * starting from NotYetSent_j = 0, and only the packets that can leave now (min(assigned_j, CanSend_j))
 * are returned as the per-path amount. The remaining assignment is recomputed on the next call
 * with fresh state. Per-path amounts follow OTIAS; which stream bytes go on which path does not
 * (the head of the shared buffer goes first), so OTIAS' out-of-order transmission is not reproduced.
 * SRTT: scheduler-side EWMA (see PathSrtt). A subflow without an RTT sample has T = 0 (probed first).
 */
std::vector<double>
MpQuicScheduler::Eat ()
{
  NS_LOG_FUNCTION (this);
  const uint32_t n = m_subflows.size ();
  std::vector<double> tosend (n, 0.0);
  if (n <= 1)
    {
      m_lastUsedPathId = 0;
      tosend[0] = 1.0;
      return tosend;
    }

  const double mss = m_socket->GetSegSize ();
  const double appSize = m_socket->GetBytesInBuffer ();
  if (appSize <= 0)
    {
      tosend[m_lastUsedPathId < n ? m_lastUsedPathId : 0] = 1.0;
      return tosend;
    }

  std::vector<double> srtt (n), cwnd (n);
  std::vector<int64_t> canSend (n), notYet (n, 0);
  for (uint32_t j = 0; j < n; j++)
    {
      srtt[j] = PathSrtt (j);
      cwnd[j] = std::max (1.0, std::floor (m_subflows[j]->m_tcb->m_cWnd.Get () / mss));   // packets
      canSend[j] = (int64_t) (m_socket->AvailableWindow (PathId (j)) / mss);                        // Eq.(1), packets
    }

  // virtual OTIAS assignment of the backlog, one packet at a time
  int64_t backlog = (int64_t) std::ceil (appSize / mss);
  const int64_t maxIter = 20000;
  for (int64_t k = 0; k < backlog && k < maxIter; k++)
    {
      uint32_t best = 0;
      double bestT = -1;
      for (uint32_t j = 0; j < n; j++)
        {
          double wait = std::floor ((double) (notYet[j] - canSend[j]) / cwnd[j]);   // Eq.(2)
          if (wait < 0)
            {
              wait = 0;
            }
          double t = (wait + 0.5) * srtt[j];                                          // Eq.(3)
          if (bestT < 0 || t < bestT)
            {
              bestT = t;
              best = j;
            }
        }
      notYet[best]++;
      // stop once every path's immediately sendable capacity has been decided
      bool decided = true;
      for (uint32_t j = 0; j < n; j++)
        {
          if (notYet[j] < canSend[j])
            {
              decided = false;
              break;
            }
        }
      if (decided)
        {
          break;
        }
    }

  double total = 0;
  for (uint32_t j = 0; j < n; j++)
    {
      int64_t now = std::min (notYet[j], canSend[j]);
      if (now > 0)
        {
          // SendPendingData sends floor(AppSize * share / MSS) packets on path j (capped by its window)
          tosend[j] = std::min (1.0, (now * mss + mss / 2) / appSize);
          total += tosend[j];
          m_lastUsedPathId = j;
        }
      NS_LOG_LOGIC ("EAT path " << j << " srtt " << srtt[j] << " cwnd_pkts " << cwnd[j]
                                << " canSend " << canSend[j] << " assigned " << notYet[j]
                                << " sendNow " << std::max<int64_t> (now, 0));
    }
  if (total == 0)
    {
      // nothing can leave now: the earliest-arrival path is waiting for its cwnd
      uint32_t best = 0;
      for (uint32_t j = 1; j < n; j++)
        {
          if (notYet[j] > notYet[best])
            {
              best = j;
            }
        }
      m_lastUsedPathId = best;
    }
  return tosend;
}

std::vector<double>
MpQuicScheduler::Peekaboo()
{
  NS_LOG_FUNCTION (this);
  uint8_t K = m_subflows.size();
  if(EPR.size() < K)
  {
    EPR.push_back(0.0);
    A.push_back(MatrixXd::Identity(6,6));
    b.push_back(VectorXd::Constant(6,0));
  }
  std::vector<double> tosend(m_subflows.size(), 0.0);

  if (m_subflows.size() <= 1){
    m_lastUsedPathId = 0;
    tosend[m_lastUsedPathId] = 1.0;
    return tosend;
  }
  if (m_subflows[1]->m_tcb->m_lastRtt.Get().GetSeconds() == 0) {
    m_lastUsedPathId = 1;
    tosend[m_lastUsedPathId] = 1.0;
    return tosend;
  }

  Time rttS;
  Time rttF;
  uint8_t fastPathId = 1;
  uint8_t slowPathId = 0;

  if (m_subflows[0]->m_tcb->m_lastRtt >= m_subflows[1]->m_tcb->m_lastRtt){
    rttS = m_subflows[0]->m_tcb->m_lastRtt;
    rttF = m_subflows[1]->m_tcb->m_lastRtt;
    slowPathId = 0;
    fastPathId = 1;
  } else {
    rttS = m_subflows[1]->m_tcb->m_lastRtt;
    rttF = m_subflows[0]->m_tcb->m_lastRtt;
    slowPathId = 1;
    fastPathId = 0;
  }

  if (HasWindow (fastPathId)){
    m_lastUsedPathId = fastPathId;
  }else {
    for (int i = 0; i < 2; i++){
      MatrixXd zeta = A[i]*b[i];
      EPR[i] = (peek_x.transpose() * zeta).value() + 0.8 * std::sqrt(peek_x.transpose() * A[i].inverse() * peek_x);
    }

    if(EPR[fastPathId] > EPR[slowPathId]){
      m_lastUsedPathId = fastPathId; //wait
    } else {
      m_lastUsedPathId = slowPathId; //transmit on slow path
    }

    A[m_lastUsedPathId] = A[m_lastUsedPathId] + peek_x * peek_x.transpose();
    b[m_lastUsedPathId] = b[m_lastUsedPathId] + R * peek_x;

  }

  tosend[m_lastUsedPathId] = 1.0;
  return tosend;

}


void
MpQuicScheduler::PeekabooReward(uint8_t pathId, Time lastActTime)
{
  NS_LOG_FUNCTION (this);
  
  Ptr<MpQuicSubFlow> sFlow;
  for (uint8_t i = 0; i < m_subflows.size (); i++)
    {
      if (PathId (i) == pathId)
        {
          sFlow = m_subflows[i];
        }
    }
  if (!sFlow)
    {
      return;     // not among the active paths of the last scheduling decision
    }

  rtt[pathId] = sFlow->m_tcb->m_lastRtt.Get().GetDouble();
  if (rtt[0]==0) rtt[0] = 10;     // initialize rtt0 with 20ms
  if (rtt[1]==0) rtt[1] = 10;     // initialize rtt0 with 20ms
  if(pathId == 0){
    peek_x[0] = sFlow->m_tcb->m_cWnd.Get()/rtt[pathId];
    peek_x[1] = sFlow->m_tcb->m_bytesInFlight.Get()/rtt[pathId];
    peek_x[2] = sFlow->m_tcb->m_cWnd.Get()/rtt[pathId];
  } else{
    peek_x[3] = sFlow->m_tcb->m_cWnd.Get()/rtt[pathId];
    peek_x[4] = sFlow->m_tcb->m_bytesInFlight.Get()/rtt[pathId];
    peek_x[5] = sFlow->m_tcb->m_cWnd.Get()/rtt[pathId];
  }


  double rtt_f = std::min(rtt[0], rtt[1]);
  double rtt_s = std::max(rtt[0], rtt[1]);

  T_r = std::max(2*rtt_f, rtt_s);
  T_e = (Now () - lastActTime).GetMilliSeconds();
  if (T_e < 3 * T_r)
    {
      double r = 1460 * 1000 * 1e9/ (Now() - lastActTime).GetDouble();
      R = R + r * g;
      if (T_e <= T_r)
        {
          g = 0.9 * g;
        }
      else if (T_e <= 2 * T_r)
        {
          g = 0.7 * g;
        }
      else
        {
          g = 0.5 * g;
        }
    }
  
  
}


void
MpQuicScheduler::SetNumOfLostPackets(uint16_t lost){
  m_lostPackets = lost;
}


// ---- FIXED_RATIO (ID 7, lab) ----

std::vector<double>
MpQuicScheduler::ParseRatio (const std::string &ratio)
{
  std::vector<double> v;
  double sum = 0;
  std::istringstream is (ratio);
  std::string part;
  bool ok = !ratio.empty () && ratio.back () != ':';
  while (ok && std::getline (is, part, ':'))
    {
      std::istringstream ps (part);
      double x = -1;
      ok = (ps >> x) && ps.eof () && std::isfinite (x) && x >= 0;
      v.push_back (x);
      sum += x;
    }
  if (!ok || v.size () < 2 || sum <= 0)
    {
      NS_FATAL_ERROR ("TargetRatio '" << ratio << "': expected non-negative numbers per path with a "
                      "positive sum, e.g. 70:30");
    }
  for (double &x : v)
    {
      x /= sum;
    }
  return v;
}

void
MpQuicScheduler::SetTargetRatio (std::string ratio)
{
  m_ratioTarget = ParseRatio (ratio);
  m_ratioText = ratio;
  m_ratioBase = m_ratioAssigned;   // do not make up for the share of the previous target
}

std::string
MpQuicScheduler::GetTargetRatio () const
{
  return m_ratioText;
}

double
MpQuicScheduler::GetTargetShare (uint8_t i) const
{
  return i < m_ratioTarget.size () ? m_ratioTarget[i] : 0;
}

uint64_t
MpQuicScheduler::GetRatioAssigned (uint8_t i) const
{
  return i < m_ratioAssigned.size () ? m_ratioAssigned[i] : 0;
}

/* Assigns the packets that can leave now one by one to the path that is furthest behind its
 * target share. If the window of that path is full, nothing more is sent until it opens, so
 * the assigned share stays at the target. Paths with target 0 never get new data.
 * TLP/RTO probes and retransmissions do not pass through the scheduler. */
std::vector<double>
MpQuicScheduler::FixedRatio ()
{
  NS_LOG_FUNCTION (this);
  const uint32_t n = m_subflows.size ();
  std::vector<double> tosend (n, 0.0);
  if (n <= 1)
    {
      m_lastUsedPathId = 0;
      tosend[0] = 1.0;     // the only active path, whatever its target
      return tosend;
    }
  for (uint32_t j = 0; j < n; j++)
    {
      if (m_ratioTarget.size () <= PathId (j))
        {
          NS_FATAL_ERROR ("TargetRatio '" << m_ratioText << "' has no value for path " << (int) PathId (j));
        }
    }
  if (m_ratioAssigned.size () < m_ratioTarget.size ())
    {
      m_ratioAssigned.resize (m_ratioTarget.size (), 0);
      m_ratioBase.resize (m_ratioTarget.size (), 0);
    }

  const double mss = m_socket->GetSegSize ();
  const double appSize = m_socket->GetBytesInBuffer ();
  std::vector<int64_t> room (n), now (n, 0);
  uint64_t total = 0;       // packets assigned since the target was set
  for (uint32_t j = 0; j < n; j++)
    {
      room[j] = (int64_t) (m_socket->AvailableWindow (PathId (j)) / mss);
      total += m_ratioAssigned[PathId (j)] - m_ratioBase[PathId (j)];
    }

  // furthest behind its target among paths with target > 0
  auto pick = [&] () {
    int best = -1;
    double bestLag = 0;
    for (uint32_t j = 0; j < n; j++)
      {
        const uint8_t id = PathId (j);
        if (m_ratioTarget[id] <= 0)
          {
            continue;
          }
        double lag = m_ratioTarget[id] * (total + 1) - (m_ratioAssigned[id] - m_ratioBase[id]);
        if (best < 0 || lag > bestLag)
          {
            best = j;
            bestLag = lag;
          }
      }
    return best;
  };

  for (int64_t left = (int64_t) (appSize / mss); left > 0; left--)
    {
      int j = pick ();
      if (j < 0 || now[j] >= room[j])
        {
          break;
        }
      now[j]++;
      m_ratioAssigned[PathId (j)]++;
      total++;
    }

  // SendPendingData goes through the paths in order and sends floor (AppSize * share / MSS)
  // packets, AppSize being what the earlier paths left
  double rest = appSize;
  for (uint32_t j = 0; j < n; j++)
    {
      if (now[j] > 0)
        {
          tosend[j] = std::min (1.0, (now[j] * mss + mss / 2) / rest);
          rest -= now[j] * mss;
          m_lastUsedPathId = j;
        }
    }
  return tosend;
}

} // namespace ns3
