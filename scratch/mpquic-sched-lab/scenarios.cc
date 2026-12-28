/* -*- Mode:C++; c-file-style:"gnu"; indent-tabs-mode:nil; -*- */
#include "scenarios.h"
#include "visual.h"
// mpquic-bulk-send-application.h reuses bulk-send's include guard
#undef BULK_SEND_APPLICATION_H
#include "ns3/mpquic-bulk-send-application.h"

std::vector<LinkState> g_normal;   // initial (normal) state of every path
double g_maxSimTime = 60.0;

struct ScenarioEvent
{
  double tApp;
  uint32_t k;
  LinkState s;
  std::string label;
};

// ho_fade P0 stage i = 0..3 (design 4.1). Stage 2 is also the ho_long P0
// degradation, stage 3 the ho_mbb_emul P0 degradation.
static LinkState
FadeStage (const std::string &profile, uint32_t i)
{
  static const LinkState wifi5g[4] = {
                                        {18, 15, 0.005, false},
                                        {10, 35, 0.02, false},
                                        {4, 70, 0.05, false},
                                        {1, 120, 0.12, false}
                                    };
  static const LinkState drone[4] = {
                                      {14, 20, 0.01, false},
                                      {7, 45, 0.03, false},
                                      {2, 80, 0.08, false},
                                      {0.5, 120, 0.15, false}
                                    };
  return (profile == "wifi5g") ? wifi5g[i] : drone[i];
}

// ho_mbb_emul P1 before hoStart (design 4.3): weak 5G, 1 Mbps / 100 ms, normal loss.
// It is P1's initial state in that scenario (logged as the "init" row).
LinkState
MbbP1Weak (const LinkState &p1)
{
  LinkState s = {1, 100, p1.loss, false};
  return s;
}

static LinkState
WithCut (LinkState s, bool cut)
{
  s.cut = cut;
  return s;
}

// Schedules the link events of one scenario (app times). Events at or after
// maxSimTime are never applied; they are listed in one stderr warning line.
void
ScheduleScenario (const std::string &scenario, const std::string &profile, double hoStart, double hoDur)
{
  std::vector<ScenarioEvent> ev;
  const LinkState p0 = g_normal[0];
  const LinkState p1 = g_normal[1];
  if (scenario == "none")
    {
    }
  else if (scenario == "ho_fade")
    {
      for (uint32_t i = 0; i < 4; ++i)
        {
          std::ostringstream label;
          label << "fade_stage" << i;
          ev.push_back ({hoStart + i * hoDur / 4, 0, FadeStage (profile, i), label.str ()});
        }
      ev.push_back ({hoStart + hoDur + 3, 0, p0, "fade_recover"});
    }
  else if (scenario == "ho_blackout")
    {
      ev.push_back ({hoStart, 0, WithCut (p0, true), "blackout_cut"});
      ev.push_back ({hoStart + hoDur, 0, p0, "blackout_recover"});
    }
  else if (scenario == "ho_mbb_emul")
    {
      LinkState p0Fade = FadeStage (profile, 3);
      ev.push_back ({hoStart, 1, p1, "mbb_p1_up"});
      ev.push_back ({hoStart + hoDur, 0, p0Fade, "mbb_p0_degrade"});
      ev.push_back ({hoStart + hoDur + 1, 0, WithCut (p0Fade, true), "mbb_p0_cut"});
    }
  else if (scenario == "ho_mbb")
    {
      // The links of P1 are normal all the time; SchedulePathEvents opens and closes the QUIC paths
      LinkState p0Fade = FadeStage (profile, 3);
      ev.push_back ({hoStart, 1, p1, "mbb_p1_open"});
      ev.push_back ({hoStart + hoDur, 0, p0Fade, "mbb_p0_degrade"});
      ev.push_back ({hoStart + hoDur + 1, 0, p0Fade, "mbb_p0_abandon"});
    }
  else if (scenario == "ho_long")
    {
      LinkState p0Out = FadeStage (profile, 2);
      LinkState p1Shield = (profile == "wifi5g") ? LinkState {2.5, 72, 0.06, false}
                                                 : LinkState {2, 90, 0.06, false};
      ev.push_back ({hoStart, 0, p0Out, "long_p0_degrade"});
      ev.push_back ({hoStart + 10, 0, WithCut (p0Out, true), "long_p0_cut"});
      ev.push_back ({hoStart + 10 + hoDur, 0, p0Out, "long_p0_recover"});
      ev.push_back ({hoStart + 20, 1, p1Shield, "long_p1_shield"});
      ev.push_back ({hoStart + 20, 0, p0, "long_p0_return"});
    }
  else
    {
      NS_FATAL_ERROR ("Unknown --scenario '" << scenario
                      << "' (expected none | ho_fade | ho_blackout | ho_mbb | ho_mbb_emul | ho_long)");
    }

  std::ostringstream dropped;
  for (const ScenarioEvent &e : ev)
    {
      if (e.tApp >= g_maxSimTime)
        {
          dropped << " " << e.label << "@" << e.tApp;
          continue;
        }
      ScheduleLinkState (e.tApp, e.k, e.s, e.label);
    }
  if (!dropped.str ().empty ())
    {
      std::cerr << "warning: events at or after maxSimTime " << g_maxSimTime
                << " s are not applied:" << dropped.str () << std::endl;
    }
}

static void
ChangePath (Ptr<Application> app, uint8_t k, bool open)
{
  Ptr<MpquicBulkSendApplication> a = DynamicCast<MpquicBulkSendApplication> (app);
  Ptr<QuicSocketBase> sock = a ? DynamicCast<QuicSocketBase> (a->GetSocket ()) : 0;
  if (!sock)
    {
      NS_FATAL_ERROR ("ho_mbb: no client QUIC socket");
    }
  if (open)
    {
      sock->OpenPath (k);
    }
  else
    {
      sock->AbandonPath (k);
    }
  VisualPathOpen (k, open);
}

void
SchedulePathEvents (const std::string &scenario, double hoStart, double hoDur, Ptr<Application> sourceApp)
{
  if (scenario != "ho_mbb")
    {
      return;
    }
  VisualPathOpen (1, false);
  // after the link events of the same time (ScheduleScenario is called first)
  if (hoStart < g_maxSimTime)
    {
      Simulator::Schedule (Seconds (g_commStart + hoStart), &ChangePath, sourceApp, 1, true);
    }
  if (hoStart + hoDur + 1 < g_maxSimTime)
    {
      Simulator::Schedule (Seconds (g_commStart + hoStart + hoDur + 1), &ChangePath, sourceApp, 0, false);
    }
}
