/* -*- Mode:C++; c-file-style:"gnu"; indent-tabs-mode:nil; -*- */
// Handover scenarios (design 4.1-4.4): link events per scenario.
#ifndef MPQUIC_SCHED_LAB_SCENARIOS_H
#define MPQUIC_SCHED_LAB_SCENARIOS_H

#include "link-state.h"

extern std::vector<LinkState> g_normal;   // initial (normal) state of every path
extern double g_maxSimTime;

LinkState MbbP1Weak (const LinkState &p1);
void ScheduleScenario (const std::string &scenario, const std::string &profile, double hoStart, double hoDur);

#endif
