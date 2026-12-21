/* -*- Mode:C++; c-file-style:"gnu"; indent-tabs-mode:nil; -*- */
#include "nslog.h"

static std::ofstream g_nsLogFile;
static std::streambuf *g_clogBuf = 0;

void
NsLogStart (const std::string &outPrefix, const std::string &level)
{
  if (level == "off")
    {
      return;
    }
  if (level != "warn" && level != "quic-info" && level != "info")
    {
      NS_FATAL_ERROR ("Unknown --nsLog '" << level << "' (expected off | warn | quic-info | info)");
    }
  // ns-3 writes NS_LOG output to std::clog; send it to the file.
  g_nsLogFile.open ((outPrefix + "/ns-log.txt").c_str ());
  g_clogBuf = std::clog.rdbuf (g_nsLogFile.rdbuf ());
  const LogLevel prefix = static_cast<LogLevel> (LOG_PREFIX_TIME | LOG_PREFIX_NODE | LOG_PREFIX_FUNC
                                                 | LOG_PREFIX_LEVEL);
  const LogLevel base = static_cast<LogLevel> ((level == "info" ? LOG_LEVEL_INFO : LOG_LEVEL_WARN) | prefix);
  LogComponentEnableAll (base);
  if (level == "quic-info")
    {
      static const char *quic[] = {
        "MpQuicCongestionControl", "MpQuicPathManager", "MpQuicScheduler", "MpQuicSubFlow", "QuicBbr",
        "QuicCongestionControl", "QuicHeader", "QuicL4Protocol", "QuicL5Protocol", "QuicSocket",
        "QuicSocketBase", "QuicSocketFactory", "QuicSocketRxBuffer", "QuicSocketTxBuffer",
        "QuicSocketTxEdfScheduler", "QuicSocketTxPFifoScheduler", "QuicSocketTxScheduler", "QuicStream",
        "QuicStreamBase", "QuicStreamRxBuffer", "QuicStreamTxBuffer", "QuicSubheader",
        "QuicTransportParameters"};
      for (const char *c : quic)
        {
          LogComponentEnable (c, static_cast<LogLevel> (LOG_LEVEL_INFO | prefix));
        }
    }
}

void
NsLogStop ()
{
  if (g_clogBuf)
    {
      std::clog.flush ();
      std::clog.rdbuf (g_clogBuf);
      g_clogBuf = 0;
      g_nsLogFile.close ();
    }
}
