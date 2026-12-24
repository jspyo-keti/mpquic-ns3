# 1~2주차 코드 변경 기록: 무엇을, 왜 바꿨는가

이 브랜치(`feat/w1-w2-base`)는 원본 `ssjShirley/mpquic-ns3` 커밋 `99df419`(mpquic-1.2)에 **1~2주차 기준선에 필요한 변경만** 올린 것이다.
1~2주차 기준선(기존 7종 스케줄러 × dominating·competing·degrade × seed 30)은 원본 실험 프로그램
`scratch/wns3-mpquic-two-path.cc`, `wns3-mpquic-two-path-flip.cc`로 실행하므로, 바뀐 C++ 파일은 스케줄러와 소켓 두 곳뿐이다.

## C++ 변경 (커밋 3개)

| 커밋 | 파일 | 내용 |
|---|---|---|
| ① EAT·MinRTT-multi 추가 | `src/quic/model/mp-quic-scheduler.{h,cc}` | 스케줄러 ID 5(EAT), 6(MinRTT-multi) |
| ② 조기 종료 수정 | `src/quic/model/quic-socket-base.{h,cc}` | 앱이 닫기를 요청했을 때 보내지 않은 데이터가 남아 있으면 닫지 않음, 변수 초기화 |
| ③ MinRTT-multi 1 MSS 조건 | `src/quic/model/mp-quic-scheduler.cc` | cwnd 여유가 1 MSS 이상인 경로만 "사용 가능"으로 봄 |

### ① EAT(ID 5)·MinRTT-multi(ID 6) 추가

**왜**: 원본은 RR(0)·MinRTT(1)·BLEST(2)·ECF(3)·Peekaboo(4) 다섯 가지뿐이고, MinRTT·BLEST·ECF·Peekaboo는 코드상 `m_subflows[0]`과 `[1]`만 비교하는 2경로 전용이다. 비교 기준선에 "경로 수에 상관없이 동작하는" 대표 스케줄러가 필요해서 두 가지를 넣었다.

- **MinRTT-multi(6)**: Linux MPTCP 기본 스케줄러와 같은 규칙. 창(cwnd)에 여유가 있는 경로 중 RTT가 가장 작은 경로를 고른다. 여유 있는 경로가 없으면 전체 중 RTT가 가장 작은 경로.
- **EAT(5)**: OTIAS(earliest arrival time) 식 (1)~(3)을 스케줄러 안에서 근사한다.
  - 식 (1) 경로 j가 지금 보낼 수 있는 패킷 수 = 남은 창 / MSS
  - 식 (2) 그 이상은 `floor((대기 패킷 − 보낼 수 있는 수) / cwnd)` RTT만큼 기다림
  - 식 (3) 예상 도착 시각 = (대기 RTT 수 + 0.5) × SRTT
  - 보낼 데이터를 패킷 단위로 예상 도착이 가장 이른 경로에 가상 배정한 뒤 경로별 비율로 돌려준다. 경로별 송신 큐가 따로 없는 구조(공유 FIFO)라 근사이다.
- **공통**: 두 스케줄러 모두 `m_lastRtt`의 EWMA(7/8, `PathSrtt`)를 스케줄러가 직접 유지해 SRTT로 쓴다. 샘플이 없는 경로는 RTT 0으로 보아 먼저 시험한다.
- **영향**: ID 0~4의 동작은 바뀌지 않는다(새 `case`만 추가).

**코드** (커밋 `40900b9`, `git show 40900b9`):

`src/quic/model/mp-quic-scheduler.h`: 스케줄러 번호와 함수·변수 선언 추가

```diff
@@ -40,7 +40,9 @@ public:
       MIN_RTT,
       BLEST,
       ECF,
-      PEEKABOO
+      PEEKABOO,
+      EAT,              // 5: earliest (estimated) arrival time, N paths (lab)
+      MIN_RTT_MULTI     // 6: lowest RTT among paths with free cwnd, N paths (lab)
     } SchedulerType_t;
   
   /**
@@ -78,6 +80,12 @@ private:
   std::vector<double> MabDelay();
   std::vector<double> Blest();
   std::vector<double> Ecf();
+  std::vector<double> Eat();
+  std::vector<double> MinRttMulti();
+  double PathSrtt (uint8_t i);        //!< scheduler-side smoothed RTT [s] of active path i (0 = no sample yet)
+
+  std::vector <double> m_schedSrtt;   //!< EWMA(7/8) of m_lastRtt per path, kept by the scheduler
+  std::vector <double> m_schedLastSample;
 
   uint32_t m_rate;
   uint16_t m_lostPackets;
```

`src/quic/model/mp-quic-scheduler.cc`: `#include <cmath>`와 `GetNextPathIdToUse ()`의 `switch`에 새 `case` 추가

```diff
@@ -19,6 +19,7 @@
  */
 
 
+#include <cmath>
 #include "ns3/object.h"
 #include "ns3/log.h"
 #include "ns3/uinteger.h"

@@ -138,6 +139,14 @@ MpQuicScheduler::GetNextPathIdToUse()
       tosend = Peekaboo();
       break;
 
+    case EAT:
+      tosend = Eat();
+      break;
+
+    case MIN_RTT_MULTI:
+      tosend = MinRttMulti();
+      break;
+
     default:
       tosend = RoundRobin();
       break;
```

`src/quic/model/mp-quic-scheduler.cc`: `Ecf ()` 뒤에 `PathSrtt ()`, `MinRttMulti ()`, `Eat ()` 추가 (새 함수만 추가, 기존 함수는 그대로)

<details>
<summary>새 함수 전체 (198줄)</summary>

```diff
@@ -332,6 +341,204 @@ MpQuicScheduler::Ecf() //only allow two subflows
   return tosend;
 }
 
+/*
+ * Lab schedulers (IDs 5, 6).
+ *
+ * RTT input: the upstream QuicSocketState::m_smoothedRtt / m_rttVar update uses integer
+ * division (7 / 8 * srtt + 1 / 8 * sample == 0), so it alternates between the last sample and 0.
+ * The existing schedulers therefore use m_lastRtt; here we keep our own EWMA of m_lastRtt
+ * (alpha = 1/8, RFC 6298), updated whenever a new sample value is observed.
+ *
+ * Index convention (same as the existing schedulers): index i of m_subflows (active subflows)
+ * is used as the path id for m_socket->AvailableWindow (i) / BytesInFlight (i) and in the
+ * returned vector.
+ */
+double
+MpQuicScheduler::PathSrtt (uint8_t i)
+{
+  if (m_schedSrtt.size () < m_subflows.size ())
+    {
+      m_schedSrtt.resize (m_subflows.size (), 0.0);
+      m_schedLastSample.resize (m_subflows.size (), 0.0);
+    }
+  double sample = m_subflows[i]->m_tcb->m_lastRtt.Get ().GetSeconds ();
+  if (sample <= 0)
+    {
+      return m_schedSrtt[i];
+    }
+  if (sample != m_schedLastSample[i])
+    {
+      m_schedSrtt[i] = (m_schedSrtt[i] == 0) ? sample : 0.875 * m_schedSrtt[i] + 0.125 * sample;
+      m_schedLastSample[i] = sample;
+    }
+  return m_schedSrtt[i];
+}
+
+/*
+ * MinRTT-multi: N-path lowest-RTT-first.
+ * Port of ns-3 MPTCP MpTcpSchedulerFastestRTT::FindFastestSubflowWithFreeWindow (Coudron et al.)
+ * and Linux MPTCP default scheduler get_available_subflow(): among paths whose congestion
+ * window has room, pick the one with the lowest smoothed RTT. A path without an RTT sample
+ * is preferred (srtt 0 == lowest, as in Linux), so new paths get probed. If no path has room,
+ * nothing can be sent now; return the lowest-RTT path (SendPendingData sends 0 bytes).
+ * No penalisation / opportunistic retransmission (not expressible in this scheduler API).
+ */
+std::vector<double>
+MpQuicScheduler::MinRttMulti ()
+{
+  NS_LOG_FUNCTION (this);
+  std::vector<double> tosend (m_subflows.size (), 0.0);
+  if (m_subflows.size () <= 1)
+    {
+      m_lastUsedPathId = 0;
+      tosend[0] = 1.0;
+      return tosend;
+    }
+
+  int best = -1, bestAny = 0;
+  double bestRtt = 0, bestAnyRtt = -1;
+  for (uint8_t i = 0; i < m_subflows.size (); i++)
+    {
+      double rtt = PathSrtt (i);
+      if (bestAnyRtt < 0 || rtt < bestAnyRtt)
+        {
+          bestAnyRtt = rtt;
+          bestAny = i;
+        }
+      if (m_socket->AvailableWindow (i) == 0)
+        {
+          continue;
+        }
+      if (best < 0 || rtt < bestRtt)
+        {
+          best = i;
+          bestRtt = rtt;
+        }
+    }
+  m_lastUsedPathId = (best >= 0) ? best : bestAny;
+  NS_LOG_INFO ("MinRTT-multi path " << (int) m_lastUsedPathId << " srtt " << PathSrtt (m_lastUsedPathId)
+                                     << (best < 0 ? " (no free cwnd)" : ""));
+  tosend[m_lastUsedPathId] = 1.0;
+  return tosend;
+}
+
+/*
+ * EAT = OTIAS (Yang, Wang, Amer, "Out-of-order Transmission for In-order Arrival Scheduling
+ * for Multipath TCP", AINA Workshops 2014, Fig. 3, Eq. (1)-(3)), in packets (MSS units):
+ *   CanSend_j   = Cwnd_j - Outstanding_j                                  (1)
+ *   RTTsWait_j  = floor( (NotYetSent_j - CanSend_j) / Cwnd_j )            (2)  (clamped at 0)
+ *   T_j         = (RTTsWait_j + 0.5) * SRTT_j                             (3)
+ * Every packet i is scheduled, one MSS at a time, to the subflow with the smallest T_j, including
+ * subflows whose cwnd is currently full; it is then sent when that subflow's cwnd opens.
+ *
+ * Approximation for this MPQUIC code base (scheduler-only, "variant B"):
+ * the send buffer is one shared FIFO, there are no per-subflow NotYetSent queues. On every call
+ * the backlog (m_txBuffer AppSize) is therefore assigned virtually, packet by packet, with Eq.(1)-(3)
+ * starting from NotYetSent_j = 0, and only the packets that can leave now (min(assigned_j, CanSend_j))
+ * are returned as the per-path amount. The remaining assignment is recomputed on the next call
+ * with fresh state. Per-path amounts follow OTIAS; which stream bytes go on which path does not
+ * (the head of the shared buffer goes first), so OTIAS' out-of-order transmission is not reproduced.
+ * SRTT: scheduler-side EWMA (see PathSrtt). A subflow without an RTT sample has T = 0 (probed first).
+ */
+std::vector<double>
+MpQuicScheduler::Eat ()
+{
+  NS_LOG_FUNCTION (this);
+  const uint32_t n = m_subflows.size ();
+  std::vector<double> tosend (n, 0.0);
+  if (n <= 1)
+    {
+      m_lastUsedPathId = 0;
+      tosend[0] = 1.0;
+      return tosend;
+    }
+
+  const double mss = m_socket->GetSegSize ();
+  const double appSize = m_socket->GetBytesInBuffer ();
+  if (appSize <= 0)
+    {
+      tosend[m_lastUsedPathId < n ? m_lastUsedPathId : 0] = 1.0;
+      return tosend;
+    }
+
+  std::vector<double> srtt (n), cwnd (n);
+  std::vector<int64_t> canSend (n), notYet (n, 0);
+  for (uint32_t j = 0; j < n; j++)
+    {
+      srtt[j] = PathSrtt (j);
+      cwnd[j] = std::max (1.0, std::floor (m_subflows[j]->m_tcb->m_cWnd.Get () / mss));   // packets
+      canSend[j] = (int64_t) (m_socket->AvailableWindow (j) / mss);                        // Eq.(1), packets
+    }
+
+  // virtual OTIAS assignment of the backlog, one packet at a time
+  int64_t backlog = (int64_t) std::ceil (appSize / mss);
+  const int64_t maxIter = 20000;
+  for (int64_t k = 0; k < backlog && k < maxIter; k++)
+    {
+      uint32_t best = 0;
+      double bestT = -1;
+      for (uint32_t j = 0; j < n; j++)
+        {
+          double wait = std::floor ((double) (notYet[j] - canSend[j]) / cwnd[j]);   // Eq.(2)
+          if (wait < 0)
+            {
+              wait = 0;
+            }
+          double t = (wait + 0.5) * srtt[j];                                          // Eq.(3)
+          if (bestT < 0 || t < bestT)
+            {
+              bestT = t;
+              best = j;
+            }
+        }
+      notYet[best]++;
+      // stop once every path's immediately sendable capacity has been decided
+      bool decided = true;
+      for (uint32_t j = 0; j < n; j++)
+        {
+          if (notYet[j] < canSend[j])
+            {
+              decided = false;
+              break;
+            }
+        }
+      if (decided)
+        {
+          break;
+        }
+    }
+
+  double total = 0;
+  for (uint32_t j = 0; j < n; j++)
+    {
+      int64_t now = std::min (notYet[j], canSend[j]);
+      if (now > 0)
+        {
+          // SendPendingData sends floor(AppSize * share / MSS) packets on path j (capped by its window)
+          tosend[j] = std::min (1.0, (now * mss + mss / 2) / appSize);
+          total += tosend[j];
+          m_lastUsedPathId = j;
+        }
+      NS_LOG_LOGIC ("EAT path " << j << " srtt " << srtt[j] << " cwnd_pkts " << cwnd[j]
+                                << " canSend " << canSend[j] << " assigned " << notYet[j]
+                                << " sendNow " << std::max<int64_t> (now, 0));
+    }
+  if (total == 0)
+    {
+      // nothing can leave now: the earliest-arrival path is waiting for its cwnd
+      uint32_t best = 0;
+      for (uint32_t j = 1; j < n; j++)
+        {
+          if (notYet[j] > notYet[best])
+            {
+              best = j;
+            }
+        }
+      m_lastUsedPathId = best;
+    }
+  return tosend;
+}
+
 std::vector<double>
 MpQuicScheduler::Peekaboo()
 {
```

</details>

### ② 조기 종료 수정 (`QuicSocketBase::OnReceivedAckFrame`, upstream issue #6)

**문제**: 앱(MpquicBulkSend)이 데이터를 모두 넘기고 닫기를 요청하면, 원본은 모든 경로의 송신 목록(sent list)이 **잠깐이라도 비는 순간** 연결을 닫았다. 아직 보내지 않은 앱 데이터가 버퍼에 남아 있어도 닫혀서 전송이 중간에 잘렸다. 또 그 판단에 쓰는 `m_appCloseSentListNoEmpty`가 초기화되지 않은 변수였다(issue #6, 정의되지 않은 동작).

**수정**:
- 조건에 `m_txBuffer->AppSize () == 0`을 추가했다. 모든 송신 목록이 비어 있고 **보낼 앱 데이터도 없을 때만** 닫는다.
- `int m_appCloseSentListNoEmpty {0};`으로 초기화했다.

**코드** (커밋 `97282a5`, `git show 97282a5`):

`src/quic/model/quic-socket-base.h`

```diff
@@ -949,7 +949,7 @@ protected:
   double GetOliaAlpha(uint8_t pathId);
   
   void UpdateReward (uint32_t oldValue, uint32_t newValue);
-  int m_appCloseSentListNoEmpty;
+  int m_appCloseSentListNoEmpty {0};   //!< lab fix: was uninitialized (upstream issue #6)
   Time lastAckTime;
 };
```

`src/quic/model/quic-socket-base.cc`: `QuicSocketBase::OnReceivedAckFrame ()`

```diff
@@ -2334,7 +2334,10 @@ QuicSocketBase::OnReceivedAckFrame (QuicSubheader &sub)
   // Find lost packets
   std::vector<Ptr<QuicSocketTxItem> > lostPackets = m_txBuffer->DetectLostPackets (pathId);
 
-  if (m_appCloseSentListNoEmpty && m_txBuffer->SentListIsEmpty()){
+  // lab fix (2026-12-07, user-approved): the application asked to close while data was outstanding; close
+  // only when nothing is outstanding on any path AND no application data is still waiting to be sent.
+  // (upstream closed as soon as all sent lists were momentarily empty, dropping the unsent data)
+  if (m_appCloseSentListNoEmpty && m_txBuffer->SentListIsEmpty() && m_txBuffer->AppSize () == 0){
     Close();
   }
```

**근거** (2026-12-07, 630회를 수정 전후로 비교):

| 구분 | 수 |
|---|---|
| 완료 시간·마지막 offset·수신 프레임 수까지 완전히 같음 | 375 / 630 |
| 달라짐 | 255 / 630 (모두 수정 전 코드가 중간에 닫은 실행) |
| 상태 ok (offset > 5,000,000) | 수정 전 509 → 수정 후 624 |

- 달라진 255회는 수정 후 같은 궤적을 그대로 이어서 끝까지 보냈다. 시뮬레이션은 결정적이라 닫히기 전까지는 출력이 바이트 단위로 같다.
- 그중 134회는 수정 전에도 "완료"로 집계돼 있었다. 완료 판정이 5,000,000 B(5,242,800의 95.4%)라 95.4~99.9%에서 잘린 실행이 완료로 세어졌던 것이다. 예: dominating RR seed 3은 12.98초에 5,112,920 B에서 끝났는데, 수정 후 13.44초에 5,242,800 B를 다 받았다.
- 끝까지 받았던 실행의 결과는 바뀌지 않는다. 바뀌는 것은 잘렸던 실행뿐이다.

이 수정이 없으면 기준선의 완료 시간이 "잘린 시각"을 포함하게 되어 스케줄러 비교가 왜곡된다.

### ③ MinRTT-multi: cwnd 여유 1 MSS 이상인 경로만 사용

**문제**: 처음 구현은 `AvailableWindow (i) == 0`인 경로만 "꽉 참"으로 봤다. 창이 1~MSS−1 바이트만 남은 경로가 RTT가 가장 작으면 그 경로가 선택되는데, `SendPendingData`는 MSS보다 작은 조각을 보내지 않아(silly window 방지) 아무것도 나가지 않았다. 그동안 창에 여유가 있는 다른 경로는 놀았다.

**수정**: `AvailableWindow (i) < MSS`이면 건너뛴다. Linux out-of-tree MPTCP(`mptcp_is_temp_unavailable`, in_flight ≥ cwnd)와 같은 기준이다.

**코드** (커밋 `5fd175a`): `src/quic/model/mp-quic-scheduler.cc`의 `MinRttMulti ()`

```diff
@@ -397,6 +397,11 @@ MpQuicScheduler::MinRttMulti ()
 
   int best = -1, bestAny = 0;
   double bestRtt = 0, bestAnyRtt = -1;
+  // a path is usable only if its cwnd has room for one more segment (Linux out-of-tree MPTCP:
+  // mptcp_is_temp_unavailable, in_flight >= cwnd). Before this fix the test was AvailableWindow == 0, so a path
+  // with 1..MSS-1 bytes left was picked, SendPendingData sent nothing (silly-window check) and the next path
+  // stayed idle although it had room.
+  const uint32_t mss = m_socket->GetSegSize ();
   for (uint8_t i = 0; i < m_subflows.size (); i++)
     {
       double rtt = PathSrtt (i);
@@ -405,7 +410,7 @@ MpQuicScheduler::MinRttMulti ()
           bestAnyRtt = rtt;
           bestAny = i;
         }
-      if (m_socket->AvailableWindow (i) == 0)
+      if (m_socket->AvailableWindow (i) < mss)
         {
           continue;
         }
```

**근거** (2026-12-14 기준선 재측정, 수정 전 `2026-12-07` 결과와 같은 seed 짝 비교):

| 시나리오 | 완료 시간 중앙값 (전 → 후) | 빨라진 / 느려진 seed | Wilcoxon p |
|---|---|---|---|
| competing | 5.99 → 4.02 초 | 29 / 1 | ≈ 0 |
| dominating | 11.23 → 11.04 초 | 15 / 15 | 0.60 |
| degrade | 11.03 → 10.85 초 | 18 / 11 | 0.57 |

- 다른 6종 스케줄러의 결과는 두 실행에서 완전히 같다.
- 효과는 competing에서만 크다. competing에서는 P0(RTT가 작은 경로)의 창이 1 MSS 미만으로 남는 순간이 잦기 때문이다.

**의도된 구현으로 유지 (2026-12-17 결정)**: 이 조건은 시뮬레이터 제약을 우회한 것이 아니라 MinRTT-multi(새로 넣은 스케줄러)를 참조 알고리즘인 Linux MPTCP 기본 스케줄러와 같게 맞춘 것이다. 시뮬레이터 코드(`QuicSocketBase::SendPendingData` 등)는 바꾸지 않는다.

**비교할 때 주의**: 원본 MinRTT·BLEST·ECF는 지금도 `AvailableWindow (fast) > 0`이면 빠른 경로를 고른다(`mp-quic-scheduler.cc`의 각 스케줄러). 창이 1 MSS 미만으로 남은 빠른 경로를 고르면 아무것도 보내지 못하는 현상이 원본 스케줄러에는 그대로 있다. 따라서 MinRTT와 MinRTT-multi의 차이(특히 competing)에는 "N경로 대응"뿐 아니라 이 조건 차이가 포함된다. 원본 스케줄러의 이 동작은 바꾸지 않고 관찰 사항으로 기록한다.

### ④ 손실 단위 옵션 `LossUnit` (브랜치 `feat/w1-w2-packet-loss`)

**문제**: `RateErrorModel`의 기본 단위가 바이트라서 `LossRate=8e-6`은 1,502 B 패킷에서 약 1.2%가 된다. 논문 Table 1은 0~0.08%다.

**수정**: `scratch/wns3-mpquic-two-path.cc`, `wns3-mpquic-two-path-flip.cc`. 기본값은 `byte`라서 옵션을 주지 않으면 원본과 같다.

```cpp
// before
    Ptr<RateErrorModel> em = CreateObjectWithAttributes<RateErrorModel> (
    "RanVar", StringValue ("ns3::UniformRandomVariable[Min=0.0|Max=1.0]"),
    "ErrorRate", DoubleValue (stod(lossrate)));
// after
    cmd.AddValue ("LossUnit", "what LossRate counts: byte (original scripts) or packet (IP packet)", lossunit);
    ...
    "ErrorUnit", EnumValue (lossunit == "packet" ? RateErrorModel::ERROR_UNIT_PACKET : RateErrorModel::ERROR_UNIT_BYTE),
    "ErrorRate", DoubleValue (stod(lossrate)));
```

- `scenarios.json`: `LossUnit` `packet`, `loss` 8e-6 → 0.0008, 1e-6 → 0.0001
- `run_sweep.py`: `LossUnit`을 프로그램에 넘기고 `runs.csv`에 `loss_unit` 열을 추가

검증과 결과: [`packet-loss.md`](packet-loss.md)

### ⑤ cwnd 기록 옵션 `CwndTrace` (같은 브랜치)

- 두 프로그램에 `--CwndTrace=1`을 추가했다(기본 꺼짐). `wns3-mpquic-two-path-cwnd.cc`와 같은 형식으로 `scheduler<N>-cwnd-change-{0,1}.txt`를 쓴다. degrade 프로그램에는 cwnd 기록이 없어서 그림을 그릴 수 없었다.
- `loss_compare.py`: 손실 변경 전후를 한 그림에 겹쳐 그린다.

### ⑥ 종료 시각 옵션 `SimEnd` (같은 브랜치)

종료 시각이 30초로 고정돼 있어 20 MB 전송이 중간에 잘린다. 두 프로그램에 옵션을 추가했다. 기본값은 30이고, 옵션을 주지 않은 결과는 전과 같다(21회 확인).

```cpp
// before
    int simulationEndTime = 30;
// after
    cmd.AddValue ("SimEnd", "end of the simulation in seconds", simulationEndTime);   // 기본값 30
```

- `cond_compare.py`: 손실 2종 × 혼잡 제어 2종을 겹쳐 그린다. 결과: [`cc-loss-20mb.md`](cc-loss-20mb.md)

## 스크립트 (이 폴더)

| 파일 | 메모 |
|---|---|
| `run_sweep.py` | 이 폴더가 저장소 안(`<repo>/1w-2w`)에 있으면 그 저장소를 씀. 스케줄러 번호를 헤더에서 읽을 때 `= 20` 같은 지정값도 처리 |
| `scenarios.json` | 그룹 w1 (dominating·competing·degrade)만 |
| `analyze.py`, `paper_figs.py`, `reference.csv` | 요약표·논문 형식 그림 (`reference.csv`는 비어 있는 참고값 표) |
| `stats.py` | 기준선 복사본은 `1w-2w/baseline/` |
| `summary.py` | 요약표·그림 |
| `setup.sh` | 포크를 먼저 복제한 뒤 실행(원본 복제 단계 없음), GCC 11 수정은 99df419에 이미 있어 확인만, 저장소 = 이 폴더의 상위, `waf configure`를 3번까지 재시도(Windows 바인드 마운트에서 configure 시험 프로그램이 잠시 잠겨 실패하는 경우가 있음) |

## 확인한 원본 코드 동작 (핸드오버 과업의 코드 점검에 참고)

아래는 이 브랜치에서 바꾸지 않은 원본 동작이다.

- 타임아웃·손실 재전송은 **손실이 난 경로로만** 보낸다(`QuicSocketBase::DoRetransmit (lostPackets, pathId)`).
- `QuicSubheader::IsAck ()`는 ACK만 보고 MP_ACK는 보지 않는다(`IsMpAck` 별도). "ACK만 든 패킷" 판정에 영향이 있다.
- 한 경로의 데이터 방향을 끊으면(손실 1) 송신 측은 약 0.8초 뒤부터 그 경로로 아무것도 보내지 않는다. 경로를 다시 살려도 그 경로를 다시 쓰지 않았다.
- 2경로 중 하나가 끊기면 남은 경로가 살아 있어도 120초 안에 전송을 끝내지 못했다. 3경로에서는 끝났다.
- 위 두 관찰은 seed 1에서 확인한 것이다. 원인은 코드로 확인하지 않았다.
