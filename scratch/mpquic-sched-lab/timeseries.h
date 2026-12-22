/* -*- Mode:C++; c-file-style:"gnu"; indent-tabs-mode:nil; -*- */
// Time-series tracking (timeseries.csv, default on; graphs with --netsim / --anim).
// Same columns for every scenario and scheduler: the 14 Layer A columns of the task brief first
// (3w-4w/log_columns.py), then diagnosis columns ("_total" = cumulative).
#ifndef MPQUIC_SCHED_LAB_TIMESERIES_H
#define MPQUIC_SCHED_LAB_TIMESERIES_H

#include "topology.h"

void TimeseriesSetup (const std::string &outPrefix, double tsInterval, double commStart, double stopTime,
                      Ptr<Application> sourceApp, FlowMonitorHelper *flowmon, Ptr<FlowMonitor> monitor,
                      const std::vector<PathLinks> *paths, Ptr<Node> cli, Ptr<Node> srv,
                      const uint64_t *appRxBytes,
                      Ptr<netsimulyzer::Orchestrator> nsOrch, AnimationInterface *anim);
void TimeseriesEvent (uint32_t k, double tApp, const std::string &label);   // link event of path k
void TimeseriesLastSample ();   // after Simulator::Run: the bin that ends exactly at the stop time
void TimeseriesClose ();
// Percentile (0..100, nearest rank) of the one-way delay in ms of QUIC packets with STREAM data,
// client IPv4 send -> server IPv4 delivery (after reassembly); lost packets are not counted. -1 = none.
double TimeseriesDelayPct (double pct);

#endif
