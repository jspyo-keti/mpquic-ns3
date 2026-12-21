/* -*- Mode:C++; c-file-style:"gnu"; indent-tabs-mode:nil; -*- */
// Path profiles, N-path topology, interface check, flow -> path mapping.
#ifndef MPQUIC_SCHED_LAB_TOPOLOGY_H
#define MPQUIC_SCHED_LAB_TOPOLOGY_H

#include "lab-common.h"

// Link profile of one path (bottleneck A-B). Rates in Mbps, one-way delay in ms,
// loss as packet loss rate. Range [a, b]; profile defaults use a = b (fixed).
struct PathSpec
{
  double rateA, rateB, delayA, delayB, loss;
};

// Devices and endpoint addresses of one path.
// neck.Get (0) = router A side, neck.Get (1) = router B side.
struct PathLinks
{
  Ptr<Node> ra, rb;
  NetDeviceContainer acc0, neck, acc1;
  Ipv4Address cliAddr, srvAddr;
};

std::vector<PathSpec> MakeProfile (const std::string &profile);
std::vector<PathLinks> BuildTopology (Ptr<Node> cli, Ptr<Node> srv, const std::vector<PathSpec> &spec);
void CheckInterfaceOrder (Ptr<Node> n, const std::vector<PathLinks> &paths, bool client);
int DataFlowPath (const Ipv4FlowClassifier::FiveTuple &t, const std::vector<PathLinks> &paths);

#endif
