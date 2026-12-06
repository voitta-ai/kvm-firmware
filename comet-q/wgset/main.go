// wgset: apply the [Interface] PrivateKey and the [Peer] of a WireGuard .conf to an existing interface (made by
// wireguard-go), the part of `wg setconf` a KVM without wireguard-tools needs. Keys are read from the file, never
// from the command line.
//
//	wgset <interface> <file.conf>
//	wgset show <interface>        handshake age and bytes, no keys
package main

import (
	"bufio"
	"fmt"
	"net"
	"os"
	"strconv"
	"strings"
	"time"

	"golang.zx2c4.com/wireguard/wgctrl"
	"golang.zx2c4.com/wireguard/wgctrl/wgtypes"
)

func fail(f string, a ...any) { fmt.Fprintf(os.Stderr, "wgset: "+f+"\n", a...); os.Exit(1) }

func main() {
	if len(os.Args) == 3 && os.Args[1] == "show" {
		show(os.Args[2])
		return
	}
	if len(os.Args) == 3 && os.Args[1] == "age" {
		age(os.Args[2])
		return
	}
	if len(os.Args) != 3 {
		fail("usage: wgset <interface> <file.conf> | wgset show <interface>")
	}
	ifname, path := os.Args[1], os.Args[2]
	f, err := os.Open(path)
	if err != nil {
		fail("%v", err)
	}
	defer f.Close()
	cfg := wgtypes.Config{ReplacePeers: true}
	var peer *wgtypes.PeerConfig
	section := ""
	sc := bufio.NewScanner(f)
	for sc.Scan() {
		line := strings.TrimSpace(sc.Text())
		if i := strings.Index(line, "#"); i >= 0 {
			line = strings.TrimSpace(line[:i])
		}
		if line == "" {
			continue
		}
		if strings.HasPrefix(line, "[") {
			section = strings.ToLower(strings.Trim(line, "[]"))
			if section == "peer" {
				cfg.Peers = append(cfg.Peers, wgtypes.PeerConfig{ReplaceAllowedIPs: true})
				peer = &cfg.Peers[len(cfg.Peers)-1]
			}
			continue
		}
		k, v, ok := strings.Cut(line, "=")
		if !ok {
			continue
		}
		k, v = strings.ToLower(strings.TrimSpace(k)), strings.TrimSpace(v)
		switch {
		case section == "interface" && k == "privatekey":
			key, err := wgtypes.ParseKey(v)
			if err != nil {
				fail("bad PrivateKey")
			}
			cfg.PrivateKey = &key
		case section == "interface" && k == "listenport":
			p, _ := strconv.Atoi(v)
			cfg.ListenPort = &p
		case section == "peer" && k == "publickey":
			key, err := wgtypes.ParseKey(v)
			if err != nil {
				fail("bad PublicKey")
			}
			peer.PublicKey = key
		case section == "peer" && k == "presharedkey":
			key, err := wgtypes.ParseKey(v)
			if err != nil {
				fail("bad PresharedKey")
			}
			peer.PresharedKey = &key
		case section == "peer" && k == "endpoint":
			a, err := net.ResolveUDPAddr("udp", v)
			if err != nil {
				fail("endpoint %s: %v", v, err)
			}
			peer.Endpoint = a
		case section == "peer" && k == "persistentkeepalive":
			s, _ := strconv.Atoi(v)
			d := time.Duration(s) * time.Second
			peer.PersistentKeepaliveInterval = &d
		case section == "peer" && k == "allowedips":
			for _, c := range strings.Split(v, ",") {
				_, n, err := net.ParseCIDR(strings.TrimSpace(c))
				if err != nil {
					fail("AllowedIPs %s: %v", c, err)
				}
				peer.AllowedIPs = append(peer.AllowedIPs, *n)
			}
		}
		// Address, DNS and MTU are the caller's to apply (ip addr, resolv.conf, ip link mtu).
	}
	if cfg.PrivateKey == nil || len(cfg.Peers) == 0 {
		fail("%s has no PrivateKey or no [Peer]", path)
	}
	c, err := wgctrl.New()
	if err != nil {
		fail("%v", err)
	}
	defer c.Close()
	if err := c.ConfigureDevice(ifname, cfg); err != nil {
		fail("configure %s: %v", ifname, err)
	}
	fmt.Printf("wgset: %s configured, %d peer(s)\n", ifname, len(cfg.Peers))
}

func show(ifname string) {
	c, err := wgctrl.New()
	if err != nil {
		fail("%v", err)
	}
	defer c.Close()
	d, err := c.Device(ifname)
	if err != nil {
		fail("%v", err)
	}
	for _, p := range d.Peers {
		age := "never"
		if !p.LastHandshakeTime.IsZero() {
			age = time.Since(p.LastHandshakeTime).Round(time.Second).String() + " ago"
		}
		fmt.Printf("peer endpoint=%v handshake=%s rx=%d tx=%d\n", p.Endpoint, age, p.ReceiveBytes, p.TransmitBytes)
	}
}

// age prints the seconds since the first peer's last handshake (negative when it lies in the future, as after a boot
// with a wrong clock), or "never". For the watchdog in S90voitta-wg.
func age(ifname string) {
	c, err := wgctrl.New()
	if err != nil {
		fail("%v", err)
	}
	defer c.Close()
	d, err := c.Device(ifname)
	if err != nil {
		fail("%v", err)
	}
	if len(d.Peers) == 0 || d.Peers[0].LastHandshakeTime.IsZero() {
		fmt.Println("never")
		return
	}
	fmt.Println(int64(time.Since(d.Peers[0].LastHandshakeTime).Seconds()))
}
