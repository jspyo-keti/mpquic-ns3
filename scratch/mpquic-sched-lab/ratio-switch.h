/* -*- Mode:C++; c-file-style:"gnu"; indent-tabs-mode:nil; -*- */
// FixedRatio (SchedulerType 7): change the target ratio at given app times (--ratioAt).
#ifndef MPQUIC_SCHED_LAB_RATIO_SWITCH_H
#define MPQUIC_SCHED_LAB_RATIO_SWITCH_H

#include "lab-common.h"

struct RatioChange
{
  double tApp;
  std::string ratio;
};

// "2.0=0:100,4.0=70:30" -> changes; fatal if a time or ratio is invalid. Empty text = no change.
std::vector<RatioChange> ParseRatioAt (const std::string &text, uint32_t nPaths);
void ScheduleRatioChanges (const std::vector<RatioChange> &changes, double commStart, Ptr<Application> sourceApp);

#endif
