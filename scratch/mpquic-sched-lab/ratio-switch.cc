/* -*- Mode:C++; c-file-style:"gnu"; indent-tabs-mode:nil; -*- */
#include "ratio-switch.h"
// mpquic-bulk-send-application.h reuses bulk-send's include guard
#undef BULK_SEND_APPLICATION_H
#include "ns3/mpquic-bulk-send-application.h"

// protected member of QuicSocketBase, reached with a member pointer (as QuicPeek in timeseries.cc)
struct SchedulerPeek : public QuicSocketBase
{
  static Ptr<MpQuicScheduler> QuicSocketBase::*Scheduler ()
  {
    return &SchedulerPeek::m_scheduler;
  }
};

std::vector<RatioChange>
ParseRatioAt (const std::string &text, uint32_t nPaths)
{
  std::vector<RatioChange> out;
  std::istringstream is (text);
  std::string part;
  while (std::getline (is, part, ','))
    {
      RatioChange c;
      std::string::size_type eq = part.find ('=');
      std::istringstream ts (part.substr (0, eq));
      if (eq == std::string::npos || !(ts >> c.tApp) || !ts.eof () || !(c.tApp > 0)
          || (!out.empty () && c.tApp <= out.back ().tApp))
        {
          NS_FATAL_ERROR ("--ratioAt '" << text << "': expected increasing app times > 0, "
                          "e.g. 2.0=0:100,4.0=70:30");
        }
      c.ratio = part.substr (eq + 1);
      if (MpQuicScheduler::ParseRatio (c.ratio).size () != nPaths)
        {
          NS_FATAL_ERROR ("--ratioAt '" << c.ratio << "': expected " << nPaths << " values");
        }
      out.push_back (c);
    }
  return out;
}

static void
ApplyRatio (Ptr<Application> app, std::string ratio)
{
  Ptr<MpquicBulkSendApplication> a = DynamicCast<MpquicBulkSendApplication> (app);
  Ptr<QuicSocketBase> sock = a ? DynamicCast<QuicSocketBase> (a->GetSocket ()) : 0;
  if (!sock)
    {
      NS_FATAL_ERROR ("--ratioAt: no client QUIC socket");
    }
  ((*sock).*SchedulerPeek::Scheduler ())->SetAttribute ("TargetRatio", StringValue (ratio));
}

void
ScheduleRatioChanges (const std::vector<RatioChange> &changes, double commStart, Ptr<Application> sourceApp)
{
  for (const RatioChange &c : changes)
    {
      Simulator::Schedule (Seconds (commStart + c.tApp), &ApplyRatio, sourceApp, c.ratio);
    }
}
