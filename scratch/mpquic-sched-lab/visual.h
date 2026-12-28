/* -*- Mode:C++; c-file-style:"gnu"; indent-tabs-mode:nil; -*- */
// Visualization (all optional): NetSimulyzer (--netsim) and NetAnim (--anim).
#ifndef MPQUIC_SCHED_LAB_VISUAL_H
#define MPQUIC_SCHED_LAB_VISUAL_H

#include "topology.h"

// Node layout. NetAnim draws y downward, NetSimulyzer upward; each tool gets its own
// mirrored y so that in both P0 is on top and P1 below (client/server in the middle).
enum LayoutFor
{
  LAYOUT_NETANIM,
  LAYOUT_NETSIM
};
void SetLayout (Ptr<Node> cli, Ptr<Node> srv, const std::vector<PathLinks> &paths, LayoutFor tool);

// NetSimulyzer orchestrator and event log; null if file is empty.
Ptr<netsimulyzer::Orchestrator> NetsimCreate (const std::string &file);
// Node models, throughput graph, colored bottleneck links, ACK view; sampled router
// transmissions to <outPrefix>/netsim-tx.csv (for 3w-4w/netsim_packets.py).
void NetsimSetup (Ptr<netsimulyzer::Orchestrator> nsOrch, Ptr<Node> cli, Ptr<Node> srv,
                  const std::vector<PathLinks> &paths, Ptr<Application> sinkApp, double netsimInterval,
                  double stopTime, const std::string &outPrefix);
Ptr<netsimulyzer::XYSeries> NsMakeSeries (Ptr<netsimulyzer::Orchestrator> orch, const std::string &name,
                                          const netsimulyzer::Color3Value &color);
// Called by ApplyLinkState: link color, cut state for netsim-tx.csv, event log line.
void VisualLinkState (uint32_t k, bool cut, const std::string &logLine);
// ho_mbb: gray link while the QUIC path is not open (no-op without --netsim).
void VisualPathOpen (uint32_t k, bool open);
// "시뮬레이션 8 s (앱 7 s)" for the current time: the viewer clock shows simulation time, files use app time
std::string BothTimes ();

// NetAnim writer with node names; window in simulation time.
AnimationInterface *NetAnimSetup (const std::string &file, bool meta, double start, double stop, Ptr<Node> cli,
                                  Ptr<Node> srv, const std::vector<PathLinks> &paths);

void VisualCleanup ();

#endif
