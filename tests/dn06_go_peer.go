// Test-only Go standard library comparison client. All DNS traffic is redirected
// to the explicitly supplied loopback fixture.
package main

import (
	"context"
	"encoding/json"
	"fmt"
	"net"
	"os"
	"time"
)

func main() {
	if len(os.Args) != 2 {
		panic("expected loopback address")
	}
	address := os.Args[1]
	host, _, err := net.SplitHostPort(address)
	if err != nil || host != "127.0.0.1" {
		panic("loopback required")
	}
	resolver := &net.Resolver{PreferGo: true, Dial: func(ctx context.Context, network, _ string) (net.Conn, error) {
		return (&net.Dialer{}).DialContext(ctx, network, address)
	}}
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	results := map[string]any{}
	_, srv, err := resolver.LookupSRV(ctx, "", "", "_svc._tcp.test.")
	if err != nil || len(srv) != 1 {
		panic(fmt.Sprint("SRV: ", err))
	}
	results["srv"] = map[string]any{"target": srv[0].Target, "port": srv[0].Port, "priority": srv[0].Priority, "weight": srv[0].Weight}
	txt, err := resolver.LookupTXT(ctx, "txt.test.")
	if err != nil || len(txt) != 1 {
		panic(fmt.Sprint("TXT: ", err))
	}
	results["txt"] = txt[0]
	mx, err := resolver.LookupMX(ctx, "mx.test.")
	if err != nil || len(mx) != 1 {
		panic(fmt.Sprint("MX: ", err))
	}
	results["mx"] = map[string]any{"target": mx[0].Host, "preference": mx[0].Pref}
	ns, err := resolver.LookupNS(ctx, "ns.test.")
	if err != nil || len(ns) != 1 {
		panic(fmt.Sprint("NS: ", err))
	}
	results["ns"] = ns[0].Host
	ptr, err := resolver.LookupAddr(ctx, "192.0.2.71")
	if err != nil || len(ptr) != 1 {
		panic(fmt.Sprint("PTR: ", err))
	}
	results["ptr"] = ptr[0]
	cname, err := resolver.LookupCNAME(ctx, "alias.test.")
	if err != nil {
		panic(fmt.Sprint("CNAME: ", err))
	}
	results["cname"] = cname
	if err := json.NewEncoder(os.Stdout).Encode(results); err != nil {
		panic(err)
	}
}
