// 用途：固件題模擬運行時（虛擬時鐘＋輸入注入＋輸出記錄）。日期：2026-12-06（M11-5）。
// 輸入（stdin）：第一行「END <毫秒>」，其後每行「A|D <毫秒> <引腳> <值>」按時間升序，表示該時刻起引腳的值。
// 輸出（stdout）：「W <微秒> <引腳> <值>」記錄 digitalWrite 的變化；「S <微秒> <文本>」記錄串口的每一行。
// 虛擬時間：delay 推進相應時長；每次 HAL 調用推進 10 微秒、每輪 loop 推進 50 微秒（避免忙等死循環）；
//           到 END 即結束（退出碼 0）。輸出超量退出碼 3。
#include "Arduino.h"
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

HardwareSerial Serial;

namespace {
struct Ev { char kind; unsigned long long t_us; int pin; int val; };
Ev *evs = nullptr; int n_ev = 0, next_ev = 0;
unsigned long long now_us = 0, end_us = 0;
int pin_in[32];      // 注入的輸入值（數字 0/1，模擬 0–1023）
int pin_out[32];     // 已寫出的值，-1 表示未寫
int pin_mode_[32];
char line[256]; int line_len = 0; int n_lines = 0, n_writes = 0;

void finish(int code) {
  if (line_len > 0) { line[line_len] = 0; printf("S %llu %s\n", now_us, line); }
  fflush(stdout);
  _exit(code);
}
void apply_events() {
  while (next_ev < n_ev && evs[next_ev].t_us <= now_us) {
    Ev &e = evs[next_ev++];
    if (e.pin >= 0 && e.pin < 32) pin_in[e.pin] = e.val;
  }
}
void advance(unsigned long long us) {
  // 逐段推進，確保到 END 時立即結束
  now_us += us;
  if (now_us >= end_us) { now_us = end_us; finish(0); }
  apply_events();
}
bool valid(int pin) { return pin >= 0 && pin < 32; }
}  // namespace

void pinMode(int pin, int mode) { if (valid(pin)) pin_mode_[pin] = mode; advance(10); }
int digitalRead(int pin) {
  advance(10);
  if (!valid(pin)) return LOW;
  if (pin_mode_[pin] == OUTPUT) return pin_out[pin] == HIGH ? HIGH : LOW;
  return pin_in[pin] ? HIGH : LOW;
}
void digitalWrite(int pin, int val) {
  advance(10);
  if (!valid(pin)) return;
  int v = val ? HIGH : LOW;
  if (pin_out[pin] != v) {
    pin_out[pin] = v;
    if (++n_writes > 20000) finish(3);
    printf("W %llu %d %d\n", now_us, pin, v);
  }
}
int analogRead(int pin) {
  advance(10);
  if (pin >= 0 && pin <= 5) pin += A0;  // analogRead(0) 等同 A0
  if (!valid(pin)) return 0;
  int v = pin_in[pin];
  return v < 0 ? 0 : (v > 1023 ? 1023 : v);
}
unsigned long millis() { advance(10); return (unsigned long)(now_us / 1000ULL); }
unsigned long micros() { advance(10); return (unsigned long)now_us; }
void delay(unsigned long ms) { advance((unsigned long long)ms * 1000ULL); }
void delayMicroseconds(unsigned int us) { advance(us); }
long map(long x, long a, long b, long c, long d) { return b == a ? c : (x - a) * (d - c) / (b - a) + c; }

size_t HardwareSerial::print(char c) {
  advance(10);
  if (c == '\r') return 1;
  if (c == '\n' || line_len >= 200) {
    line[line_len] = 0;
    if (++n_lines > 2000) finish(3);
    printf("S %llu %s\n", now_us, line);
    line_len = 0;
    if (c == '\n') return 1;
  }
  line[line_len++] = c;
  return 1;
}
size_t HardwareSerial::print(const char *s) { size_t n = 0; if (!s) return 0; while (*s) n += print(*s++); return n; }
size_t HardwareSerial::print(long v) { char b[32]; snprintf(b, sizeof b, "%ld", v); return print((const char *)b); }
size_t HardwareSerial::print(unsigned long v) { char b[32]; snprintf(b, sizeof b, "%lu", v); return print((const char *)b); }
size_t HardwareSerial::print(double v, int digits) {
  char b[64]; if (digits < 0) digits = 0; if (digits > 6) digits = 6;
  snprintf(b, sizeof b, "%.*f", digits, v); return print((const char *)b);
}

int main() {
  static Ev buf[4096];
  evs = buf;
  for (int i = 0; i < 32; i++) { pin_in[i] = HIGH; pin_out[i] = -1; pin_mode_[i] = INPUT; }
  for (int i = A0; i <= A5; i++) pin_in[i] = 0;
  unsigned long long end_ms = 0;
  if (scanf(" END %llu", &end_ms) != 1) return 2;
  end_us = end_ms * 1000ULL;
  char k; unsigned long long t; int p, v;
  while (n_ev < 4096 && scanf(" %c %llu %d %d", &k, &t, &p, &v) == 4) {
    buf[n_ev++] = Ev{k, t * 1000ULL, p, v};
  }
  apply_events();
  setup();
  for (;;) { loop(); advance(50); }
}
