/* -*- Mode:C++; c-file-style:"gnu"; indent-tabs-mode:nil; -*- */
// ns-3 log (NS_LOG_* output) saved to <outPrefix>/ns-log.txt.
#ifndef MPQUIC_SCHED_LAB_NSLOG_H
#define MPQUIC_SCHED_LAB_NSLOG_H

#include "lab-common.h"

// level: off | warn (default: error+warn of every component) | quic-info (QUIC components
// up to info, others warn) | info (every component up to info). Size and speed for 1 s of
// app time (wifi5g ho_blackout MinRTT): warn ~0.5 MB, quic-info ~60 MB (~3x slower),
// info ~98 MB (~5x slower). level_all is not offered: ns-3 routing logging crashes with it.
void NsLogStart (const std::string &outPrefix, const std::string &level);
void NsLogStop ();

#endif
