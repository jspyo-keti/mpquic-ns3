/* -*- Mode:C++; c-file-style:"gnu"; indent-tabs-mode:nil; -*- */
#include "link-state.h"
#include "visual.h"
#include "timeseries.h"

double g_commStart = 1.0;
static std::vector<PathLinks> g_paths;
static std::vector<Ptr<RateErrorModel> > g_dataEm;  // router B side device (data direction)
static std::vector<Ptr<RateErrorModel> > g_cutEm;   // router A side device (cut only)
std::ofstream g_events;

// Random stream numbers of path k: data loss 1000+10k, rate 1000+10k+1,
// delay 1000+10k+2, cut model 1000+10k+3 (its draws never change the outcome).
static int64_t
PathStream (uint32_t k, uint32_t offset)
{
  return 1000 + 10 * static_cast<int64_t> (k) + offset;
}

static Ptr<RateErrorModel>
MakePacketErrorModel (int64_t stream)
{
  Ptr<UniformRandomVariable> uv = CreateObject<UniformRandomVariable> ();
  uv->SetStream (stream);
  Ptr<RateErrorModel> em = CreateObject<RateErrorModel> ();
  em->SetAttribute ("RanVar", PointerValue (uv));
  em->SetAttribute ("ErrorUnit", EnumValue (RateErrorModel::ERROR_UNIT_PACKET));
  em->SetAttribute ("ErrorRate", DoubleValue (0.0));
  return em;
}

// Creates the two error models of every path once and attaches them; events only
// change ErrorRate afterwards.
void
InstallErrorModels (const std::vector<PathLinks> &paths)
{
  g_paths = paths;
  for (uint32_t k = 0; k < paths.size (); ++k)
    {
      Ptr<RateErrorModel> data = MakePacketErrorModel (PathStream (k, 0));
      Ptr<RateErrorModel> cut = MakePacketErrorModel (PathStream (k, 3));
      paths[k].neck.Get (1)->SetAttribute ("ReceiveErrorModel", PointerValue (data));
      paths[k].neck.Get (0)->SetAttribute ("ReceiveErrorModel", PointerValue (cut));
      g_dataEm.push_back (data);
      g_cutEm.push_back (cut);
    }
}

// Initial state of path k: value in [a, b]; random draw only when a < b.
LinkState
InitialLinkState (uint32_t k, const PathSpec &p)
{
  LinkState s = {p.rateA, p.delayA, p.loss, false};
  if (p.rateA < p.rateB)
    {
      Ptr<UniformRandomVariable> rv = CreateObject<UniformRandomVariable> ();
      rv->SetStream (PathStream (k, 1));
      s.rateMbps = rv->GetValue (p.rateA, p.rateB);
    }
  if (p.delayA < p.delayB)
    {
      Ptr<UniformRandomVariable> rv = CreateObject<UniformRandomVariable> ();
      rv->SetStream (PathStream (k, 2));
      s.delayMs = rv->GetValue (p.delayA, p.delayB);
    }
  return s;
}

void
ApplyLinkState (uint32_t k, const LinkState &s, const std::string &label)
{
  if (k >= g_paths.size ())
    {
      NS_FATAL_ERROR ("ApplyLinkState: no path " << k);
    }
  if (s.rateMbps <= 0 || s.delayMs < 0 || s.loss < 0 || s.loss > 1)
    {
      NS_FATAL_ERROR ("ApplyLinkState: bad state for path " << k << " (" << label << ")");
    }
  const PathLinks &p = g_paths[k];
  Ptr<PointToPointNetDevice> devA = DynamicCast<PointToPointNetDevice> (p.neck.Get (0));
  devA->SetDataRate (DataRate (static_cast<uint64_t> (s.rateMbps * 1e6)));
  devA->GetChannel ()->SetAttribute ("Delay", TimeValue (Time::FromDouble (s.delayMs, Time::MS)));
  g_dataEm[k]->SetAttribute ("ErrorRate", DoubleValue (s.cut ? 1.0 : s.loss));
  g_cutEm[k]->SetAttribute ("ErrorRate", DoubleValue (s.cut ? 1.0 : 0.0));

  // The initial state is applied before the client starts; it is logged at app time 0.
  double tApp = std::max (0.0, Simulator::Now ().GetSeconds () - g_commStart);
  g_events << tApp << "," << k << "," << label << "," << s.rateMbps << "," << s.delayMs
           << "," << s.loss << "," << (s.cut ? 1 : 0) << std::endl;
  TimeseriesEvent (k, tApp, label);       // trigger_event column
  std::ostringstream m;
  m << "t_app=" << tApp << " s  P" << k << " " << label << ": " << s.rateMbps << " Mbps, "
    << s.delayMs << " ms, loss " << s.loss << (s.cut ? ", CUT" : "") << "\n";
  VisualLinkState (k, s.cut, m.str ());   // NetSimulyzer link color and log (no-op without --netsim)
}

// Schedules ApplyLinkState at simulation time commStart + tApp.
void
ScheduleLinkState (double tApp, uint32_t k, LinkState s, std::string label)
{
  Time at = Seconds (g_commStart + tApp);
  if (tApp < 0 || at < Simulator::Now ())
    {
      NS_FATAL_ERROR ("ScheduleLinkState: app time " << tApp << " is in the past");
    }
  Simulator::Schedule (at - Simulator::Now (), &ApplyLinkState, k, s, label);
}
