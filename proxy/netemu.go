package main

// Ag emulatoru: trace'teki kosullari her karede tc netem ile uygular.
// Karar motorundan ayridir: karar motoru bu degerleri gormez, yalnizca kendi
// gonderimlerinin surelerinden tahmin eder. Root gerekir.

import (
	"encoding/csv"
	"fmt"
	"os"
	"os/exec"
	"strconv"
)

type netCond struct {
	rec      string
	frame    int32
	up, down float64 // Mbit/s
	delay    float64 // ms, tek yon
	loss     float64 // yuzde
	// Faz 6 (trace'te varsa): sidelink ve relay'in yukari baglantisi
	hasRelay            bool
	sl, slDelay, slLoss float64
	rUp, rDown          float64
	rDelay, rLoss       float64
}

func loadTrace(path string) ([]netCond, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	rows, err := csv.NewReader(f).ReadAll()
	if err != nil {
		return nil, err
	}
	var out []netCond
	for i, r := range rows {
		if i == 0 {
			continue // baslik: rec,frame,up_mbit,down_mbit,delay_ms,loss_pct,...
		}
		var v [4]float64
		for j := range v {
			if v[j], err = strconv.ParseFloat(r[2+j], 64); err != nil {
				return nil, fmt.Errorf("%s satir %d: %v", path, i+1, err)
			}
		}
		fr, err := strconv.Atoi(r[1])
		if err != nil {
			return nil, fmt.Errorf("%s satir %d: %v", path, i+1, err)
		}
		c := netCond{rec: r[0], frame: int32(fr), up: v[0], down: v[1], delay: v[2], loss: v[3]}
		if len(r) >= 18 { // sl_mbit,sl_delay_ms,sl_loss_pct,d_sl_m,r_up,r_down,r_delay,r_loss,...
			var x [7]float64
			for j, col := range []int{8, 9, 10, 12, 13, 14, 15} {
				if x[j], err = strconv.ParseFloat(r[col], 64); err != nil {
					return nil, fmt.Errorf("%s satir %d: %v", path, i+1, err)
				}
			}
			c.hasRelay = true
			c.sl, c.slDelay, c.slLoss = x[0], x[1], x[2]
			c.rUp, c.rDown, c.rDelay, c.rLoss = x[3], x[4], x[5], x[6]
		}
		out = append(out, c)
	}
	return out, nil
}

type emulator struct {
	relay bool // sidelink ve relay baglantilarini da uygula
	last  netCond
	set   bool
}

func netemArgs(delay, rate, loss float64) []string {
	return []string{"delay", fmt.Sprintf("%gms", delay), "rate", fmt.Sprintf("%gmbit", rate),
		"loss", fmt.Sprintf("%g%%", loss)}
}

// ns bos ise bu makinede, degilse o ad alaninda tc calistirir.
func tcNetem(ns, dev string, delay, rate, loss float64) error {
	args := append([]string{"qdisc", "replace", "dev", dev, "root", "netem"},
		netemArgs(delay, rate, loss)...)
	cmd := exec.Command("tc", args...)
	if ns != "" {
		cmd = exec.Command("ip", append([]string{"netns", "exec", ns, "tc"}, args...)...)
	}
	if out, err := cmd.CombinedOutput(); err != nil {
		return fmt.Errorf("tc %s/%s: %v: %s", ns, dev, err, out)
	}
	return nil
}

func (e *emulator) apply(c netCond) error {
	key := c
	key.rec, key.frame = "", 0
	if e.set && key == e.last {
		return nil
	}
	if !e.set || c.up != e.last.up || c.down != e.last.down || c.delay != e.last.delay ||
		c.loss != e.last.loss {
		if err := tcNetem("", "veth-ego", c.delay, c.up, c.loss); err != nil {
			return err
		}
		if err := tcNetem("mec", "veth-mec", c.delay, c.down, c.loss); err != nil {
			return err
		}
	}
	if e.relay && c.hasRelay {
		if !e.set || c.sl != e.last.sl || c.slDelay != e.last.slDelay || c.slLoss != e.last.slLoss {
			if err := tcNetem("", "veth-sl", c.slDelay, c.sl, c.slLoss); err != nil {
				return err
			}
			if err := tcNetem("relay", "veth-slr", c.slDelay, c.sl, c.slLoss); err != nil {
				return err
			}
		}
		if !e.set || c.rUp != e.last.rUp || c.rDown != e.last.rDown || c.rDelay != e.last.rDelay ||
			c.rLoss != e.last.rLoss {
			if err := tcNetem("relay", "veth-ru", c.rDelay, c.rUp, c.rLoss); err != nil {
				return err
			}
			if err := tcNetem("mec", "veth-rm", c.rDelay, c.rDown, c.rLoss); err != nil {
				return err
			}
		}
	}
	e.last, e.set = key, true
	return nil
}

// sudo ile calisinca olusan dosyalari asil kullaniciya devret.
func chownToSudoUser(paths ...string) {
	uid, err1 := strconv.Atoi(os.Getenv("SUDO_UID"))
	gid, err2 := strconv.Atoi(os.Getenv("SUDO_GID"))
	if err1 != nil || err2 != nil {
		return
	}
	for _, p := range paths {
		os.Chown(p, uid, gid)
	}
}
