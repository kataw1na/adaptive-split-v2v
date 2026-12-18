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
		out = append(out, netCond{r[0], int32(fr), v[0], v[1], v[2], v[3]})
	}
	return out, nil
}

type emulator struct {
	last netCond
	set  bool
}

func netemArgs(delay, rate, loss float64) []string {
	return []string{"delay", fmt.Sprintf("%gms", delay), "rate", fmt.Sprintf("%gmbit", rate),
		"loss", fmt.Sprintf("%g%%", loss)}
}

func (e *emulator) apply(c netCond) error {
	if e.set && c.up == e.last.up && c.down == e.last.down && c.delay == e.last.delay &&
		c.loss == e.last.loss {
		return nil
	}
	up := append([]string{"qdisc", "replace", "dev", "veth-ego", "root", "netem"},
		netemArgs(c.delay, c.up, c.loss)...)
	if out, err := exec.Command("tc", up...).CombinedOutput(); err != nil {
		return fmt.Errorf("tc (yukari): %v: %s", err, out)
	}
	down := append([]string{"netns", "exec", "mec", "tc", "qdisc", "replace", "dev", "veth-mec",
		"root", "netem"}, netemArgs(c.delay, c.down, c.loss)...)
	if out, err := exec.Command("ip", down...).CombinedOutput(); err != nil {
		return fmt.Errorf("tc (asagi): %v: %s", err, out)
	}
	e.last, e.set = c, true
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
