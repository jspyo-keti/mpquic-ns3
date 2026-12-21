/* -*- Mode:C++; c-file-style:"gnu"; indent-tabs-mode:nil; -*- */
// Link state engine: error models, ApplyLinkState, events.csv.
#ifndef MPQUIC_SCHED_LAB_LINK_STATE_H
#define MPQUIC_SCHED_LAB_LINK_STATE_H

#include "topology.h"

// Bottleneck state of one path. rate in Mbps, one-way delay in ms, loss as packet
// loss rate (data direction). cut = both directions dropped (loss 1 on both devices).
struct LinkState
{
  double rateMbps;
  double delayMs;
  double loss;
  bool cut;
};

extern double g_commStart;      // simulation time of app time 0 (--commStart)
extern std::ofstream g_events;  // events.csv

void InstallErrorModels (const std::vector<PathLinks> &paths);
LinkState InitialLinkState (uint32_t k, const PathSpec &p);
void ApplyLinkState (uint32_t k, const LinkState &s, const std::string &label);
void ScheduleLinkState (double tApp, uint32_t k, LinkState s, std::string label);

#endif
