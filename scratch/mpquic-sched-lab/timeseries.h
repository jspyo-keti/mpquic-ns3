/* -*- Mode:C++; c-file-style:"gnu"; indent-tabs-mode:nil; -*- */
// Time-series tracking (timeseries.csv, default on; graphs with --netsim / --anim).
#ifndef MPQUIC_SCHED_LAB_TIMESERIES_H
#define MPQUIC_SCHED_LAB_TIMESERIES_H

#include "topology.h"

void TimeseriesSetup (const std::string &outPrefix, double tsInterval, double commStart, double stopTime,
                      Ptr<Application> sourceApp, FlowMonitorHelper *flowmon, Ptr<FlowMonitor> monitor,
                      const std::vector<PathLinks> *paths, Ptr<Node> cli, Ptr<Node> srv,
                      const uint64_t *appRxBytes,
                      Ptr<netsimulyzer::Orchestrator> nsOrch, AnimationInterface *anim);
void TimeseriesClose ();
// Percentile (0..100, nearest rank) of the one-way delay in ms of QUIC packets with STREAM data,
// client IPv4 send -> server IPv4 delivery (after reassembly); lost packets are not counted. -1 = none.
double TimeseriesDelayPct (double pct);

#endif
