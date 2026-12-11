#!/usr/bin/env python3
"""Reproducible capacity model for Sonara (stdlib only).

Every figure in context/03-capacity-planning.md comes from this script.
Run:  python scripts/capacity_model.py
Units: decimal (1 MB = 1_000_000 B, 1 TB = 1_000_000 MB). Bitrates are kbps = 1000 bit/s.
"""
from __future__ import annotations

# ---- Assumptions (edit here, re-run, update the doc) ----------------------
SONGS = 30_000_000
ORIGINAL_MB_RANGE = (2.0, 3.5, 5.0)  # low / mid / high
AVG_SONG_SECONDS = 210  # 3.5 min; 3.5 MB at 128 kbps is ~219 s, so these agree
LADDER_KBPS = (64, 128, 320)
HLS_OVERHEAD = 0.02  # fMP4 container + playlist overhead (MPEG-TS would be ~8-10%)
VERSION_FACTOR = 1.05  # ~5% of songs keep one extra superseded version
REGISTERED_USERS = 499_000
LISTEN_MIN_PER_ACTIVE_USER = 30
QUALITY_MIX = {64: 0.20, 128: 0.60, 320: 0.20}  # share of listening time
DAU_SCENARIOS = {"literal (100% DAU)": 1.0, "optimistic (40%)": 0.40, "typical (20%)": 0.20}
PEAK_FACTOR = 3.0  # peak concurrency / average concurrency
SEGMENT_SECONDS = 6
CDN_HIT_RATIO = 0.90
EC_OVERHEAD = 1.5  # MinIO erasure coding e.g. 8 data + 4 parity
REPLICATION = 3.0  # 3x replication alternative
FFMPEG_AAC_SPEEDUP = 75  # x realtime per core (assumption, must be benchmarked)
EVENTS_PER_PLAY_MIN = 2  # start + end
HEARTBEAT_SECONDS = 30
EVENT_ROW_BYTES = 250  # row + indexes, estimate
# ---------------------------------------------------------------------------

MB, TB = 1_000_000, 1_000_000 * 1_000_000


def rendition_mb(kbps: int) -> float:
    return kbps * 1000 / 8 * AVG_SONG_SECONDS / MB


def main() -> None:
    print("== Storage ==")
    for mb in ORIGINAL_MB_RANGE:
        print(f"originals @ {mb} MB x {SONGS:,} = {SONGS * mb * MB / TB:,.1f} TB")
    orig_tb = SONGS * ORIGINAL_MB_RANGE[1] * MB / TB
    for k in LADDER_KBPS:
        print(f"  rendition {k:>3} kbps: {rendition_mb(k):6.2f} MB/song -> {SONGS * rendition_mb(k) * MB / TB:7.1f} TB")
    ladder_mb = sum(rendition_mb(k) for k in LADDER_KBPS)
    ladder_tb = SONGS * ladder_mb * MB / TB
    ladder_hls_tb = ladder_tb * (1 + HLS_OVERHEAD)
    print(f"AAC ladder raw: {ladder_mb:.2f} MB/song -> {ladder_tb:,.1f} TB; with HLS overhead {ladder_hls_tb:,.1f} TB")
    print(f"ladder / original ratio: {ladder_mb / ORIGINAL_MB_RANGE[1]:.2f}x")
    logical = (orig_tb + ladder_hls_tb) * VERSION_FACTOR
    print(f"logical (orig + AAC ladder, x{VERSION_FACTOR} versions): {logical:,.1f} TB")
    print(f"logical with Opus ladder too: {(orig_tb + 2 * ladder_hls_tb) * VERSION_FACTOR:,.1f} TB")
    no320 = sum(rendition_mb(k) for k in LADDER_KBPS if k != 320)
    lazy = (orig_tb + SONGS * no320 * MB / TB * (1 + HLS_OVERHEAD)) * VERSION_FACTOR
    print(f"logical if 320 kbps is lazy/hot-only (0% generated): {lazy:,.1f} TB")
    print(f"raw disk, erasure coding x{EC_OVERHEAD}: {logical * EC_OVERHEAD:,.1f} TB")
    print(f"raw disk, replication x{REPLICATION:.0f}: {logical * REPLICATION:,.1f} TB")

    print("\n== Listening and bandwidth ==")
    avg_kbps = sum(k * s for k, s in QUALITY_MIX.items())
    mb_per_hour = avg_kbps * 1000 / 8 * 3600 / MB
    print(f"weighted average bitrate: {avg_kbps:.1f} kbps -> {mb_per_hour:.2f} MB per listening hour")
    for name, dau_share in DAU_SCENARIOS.items():
        dau = REGISTERED_USERS * dau_share
        hours = dau * LISTEN_MIN_PER_ACTIVE_USER / 60
        egress_tb = hours * mb_per_hour * (1 + HLS_OVERHEAD) / 1e6
        avg_conc = dau * LISTEN_MIN_PER_ACTIVE_USER / 1440
        peak_conc = avg_conc * PEAK_FACTOR
        peak_gbps = peak_conc * avg_kbps * (1 + HLS_OVERHEAD) / 1e6
        avg_gbps = egress_tb * TB * 8 / 86400 / 1e9
        seg_rps = peak_conc / SEGMENT_SECONDS
        print(f"[{name}] DAU={dau:,.0f} hours/day={hours:,.0f} egress={egress_tb:.2f} TB/day ({egress_tb * 30:,.0f} TB/30d)")
        print(f"    avg concurrent={avg_conc:,.0f} peak concurrent={peak_conc:,.0f} avg={avg_gbps:.2f} Gbps peak={peak_gbps:.2f} Gbps")
        print(f"    peak segment req/s at CDN={seg_rps:,.0f}; origin @ {CDN_HIT_RATIO:.0%} hit={seg_rps * (1 - CDN_HIT_RATIO):,.0f}")
        plays = dau * LISTEN_MIN_PER_ACTIVE_USER * 60 / AVG_SONG_SECONDS
        simple = plays * EVENTS_PER_PLAY_MIN
        beats = plays * (EVENTS_PER_PLAY_MIN + AVG_SONG_SECONDS // HEARTBEAT_SECONDS)
        print(f"    plays/day={plays:,.0f} ({plays / 86400:,.0f}/s avg, {plays / 86400 * PEAK_FACTOR:,.0f}/s peak)")
        print(f"    events/day start+end={simple:,.0f} ({simple / 86400:,.0f}/s) -> {simple * EVENT_ROW_BYTES / 1e9:.2f} GB/day, {simple * EVENT_ROW_BYTES * 365 / 1e12:.2f} TB/yr")
        print(f"    events/day with {HEARTBEAT_SECONDS}s heartbeats={beats:,.0f} ({beats / 86400:,.0f}/s) -> {beats * EVENT_ROW_BYTES / 1e9:.2f} GB/day")

    print("\n== Transcoding backfill (one-off, 30M songs) ==")
    core_sec_per_song = len(LADDER_KBPS) * AVG_SONG_SECONDS / FFMPEG_AAC_SPEEDUP
    core_hours = SONGS * core_sec_per_song / 3600
    print(f"core-seconds/song={core_sec_per_song:.1f}; total core-hours={core_hours:,.0f}")
    for cores in (64, 256, 1024):
        print(f"  {cores:>4} cores -> {core_hours / cores / 24:,.1f} days")

    print("\n== Catalogue database (rough) ==")
    print(f"songs 30M x ~700 B = {SONGS * 700 / 1e9:.0f} GB; song_variants {SONGS * 3:,} rows x ~250 B = {SONGS * 3 * 250 / 1e9:.0f} GB")
    print("FTS GIN + btree indexes: plan for 2-3x table size; target 150-250 GB for the catalogue schema")


if __name__ == "__main__":
    main()
