/* -*- Mode:C++; c-file-style:"gnu"; indent-tabs-mode:nil; -*- */
// Time-series tracking (timeseries.csv, default on; graphs with --netsim / --anim).
#ifndef MPQUIC_SCHED_LAB_TIMESERIES_H
#define MPQUIC_SCHED_LAB_TIMESERIES_H

#include "topology.h"

void TimeseriesSetup (const std::string &outPrefix, double tsInterval, double commStart, double stopTime,
                      Ptr<Application> sourceApp, FlowMonitorHelper *flowmon, Ptr<FlowMonitor> monitor,
                      const std::vector<PathLinks> *paths, Ptr<Node> cli,
                      Ptr<netsimulyzer::Orchestrator> nsOrch, AnimationInterface *anim);
void TimeseriesClose ();

#endif
