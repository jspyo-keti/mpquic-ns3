/* -*- Mode:C++; c-file-style:"gnu"; indent-tabs-mode:nil; -*- */
#include "topology.h"

NS_LOG_COMPONENT_DEFINE ("MpquicSchedLabTopology");

std::vector<PathSpec>
MakeProfile (const std::string &profile)
{
  std::vector<PathSpec> spec;
  if (profile == "wifi5g")
    {
      spec.push_back ({25, 25, 5, 5, 0.0005});   // P0 Wi-Fi
      spec.push_back ({15, 15, 20, 20, 0.001});  // P1 5G
    }
  else if (profile == "drone")
    {
      spec.push_back ({20, 20, 6, 6, 0.0005});   // P0 indoor Wi-Fi / mesh
      spec.push_back ({12, 12, 25, 25, 0.002});  // P1 outdoor 5G / relay
    }
  else
    {
      NS_FATAL_ERROR ("Unknown --profile '" << profile << "' (expected wifi5g | drone)");
    }
  return spec;
}

static Ipv4Address
PathSubnet (uint32_t k, uint32_t segment)
{
  std::ostringstream os;
  os << "10." << (k + 1) << "." << segment << ".0";
  return Ipv4Address (os.str ().c_str ());
}

// Builds N paths in a loop. Client/server must already have their QUIC stack.
// Routers are created here (node ids 2+2k, 3+2k when cli=0, srv=1 were created first).
std::vector<PathLinks>
BuildTopology (Ptr<Node> cli, Ptr<Node> srv, const std::vector<PathSpec> &spec)
{
  std::vector<PathLinks> paths;
  InternetStackHelper internet;
  Ipv4AddressHelper ipv4;
  PointToPointHelper access;
  access.SetDeviceAttribute ("DataRate", StringValue ("100Mbps"));
  access.SetChannelAttribute ("Delay", StringValue ("0ms"));

  for (uint32_t k = 0; k < spec.size (); ++k)
    {
      PathLinks p;
      p.ra = CreateObject<Node> ();
      p.rb = CreateObject<Node> ();
      internet.Install (p.ra);
      internet.Install (p.rb);

      // Install and address in path order so that path k = interface k+1 on
      // the client and on the server.
      p.acc0 = access.Install (cli, p.ra);
      PointToPointHelper neck;
      neck.SetDeviceAttribute ("DataRate", DataRateValue (DataRate (static_cast<uint64_t> (spec[k].rateA * 1e6))));
      neck.SetChannelAttribute ("Delay", TimeValue (Time::FromDouble (spec[k].delayA, Time::MS)));
      p.neck = neck.Install (p.ra, p.rb);
      p.acc1 = access.Install (p.rb, srv);

      ipv4.SetBase (PathSubnet (k, 1), "255.255.255.0");
      Ipv4InterfaceContainer i1 = ipv4.Assign (p.acc0);
      ipv4.SetBase (PathSubnet (k, 2), "255.255.255.0");
      ipv4.Assign (p.neck);
      ipv4.SetBase (PathSubnet (k, 3), "255.255.255.0");
      Ipv4InterfaceContainer i3 = ipv4.Assign (p.acc1);

      p.cliAddr = i1.GetAddress (0);   // 10.<k+1>.1.1
      p.srvAddr = i3.GetAddress (1);   // 10.<k+1>.3.2
      paths.push_back (p);
    }

  // Static host routes on the endpoints; routers use global routing.
  Ipv4StaticRoutingHelper staticHelper;
  Ptr<Ipv4StaticRouting> cliRt = staticHelper.GetStaticRouting (cli->GetObject<Ipv4> ());
  Ptr<Ipv4StaticRouting> srvRt = staticHelper.GetStaticRouting (srv->GetObject<Ipv4> ());
  for (uint32_t k = 0; k < paths.size (); ++k)
    {
      std::ostringstream raAddr, rbAddr;
      raAddr << "10." << (k + 1) << ".1.2";
      rbAddr << "10." << (k + 1) << ".3.1";
      cliRt->AddHostRouteTo (paths[k].srvAddr, Ipv4Address (raAddr.str ().c_str ()), k + 1);
      srvRt->AddHostRouteTo (paths[k].cliAddr, Ipv4Address (rbAddr.str ().c_str ()), k + 1);
    }
  Ipv4GlobalRoutingHelper::PopulateRoutingTables ();
  return paths;
}

// QUIC multipath maps path k to interface k+1; abort if the order is wrong.
void
CheckInterfaceOrder (Ptr<Node> n, const std::vector<PathLinks> &paths, bool client)
{
  Ptr<Ipv4> ip = n->GetObject<Ipv4> ();
  if (ip->GetNInterfaces () != paths.size () + 1)
    {
      NS_FATAL_ERROR ("Node " << n->GetId () << " has " << ip->GetNInterfaces ()
                      << " interfaces, expected " << paths.size () + 1);
    }
  for (uint32_t k = 0; k < paths.size (); ++k)
    {
      Ipv4Address want = client ? paths[k].cliAddr : paths[k].srvAddr;
      Ipv4Address got = ip->GetAddress (k + 1, 0).GetLocal ();
      if (got != want)
        {
          NS_FATAL_ERROR ((client ? "Client" : "Server") << " interface " << k + 1
                          << " has " << got << ", expected path " << k << " address " << want);
        }
    }
}

// Path of a data-direction flow (client -> server), or -1. Path = second octet - 1.
int
DataFlowPath (const Ipv4FlowClassifier::FiveTuple &t, const std::vector<PathLinks> &paths)
{
  for (uint32_t k = 0; k < paths.size (); ++k)
    {
      if (t.destinationAddress == paths[k].srvAddr)
        {
          int path = static_cast<int> ((t.destinationAddress.Get () >> 16) & 0xff) - 1;
          int srcPath = static_cast<int> ((t.sourceAddress.Get () >> 16) & 0xff) - 1;
          if (srcPath != path)
            {
              NS_LOG_WARN ("Flow " << t.sourceAddress << " -> " << t.destinationAddress
                           << " crosses paths");
            }
          return path;
        }
    }
  return -1;
}
