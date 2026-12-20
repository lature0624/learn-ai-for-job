// 用途：Transkill 固件題模擬 HAL（Arduino 兼容子集），供 H1 一級固件題在本機沙箱判分。日期：2026-12-06（M11-5）。
// 說明：用戶 sketch 用與真板相同的 Arduino API；本頭文件把 IO 接到虛擬時鐘運行時（runtime.cpp），
//       由判分器注入隱藏的傳感器數值和按鍵序列，並記錄 digitalWrite 與 Serial 輸出。
#pragma once
#include <stdint.h>
#include <stddef.h>
#include <math.h>
#include <string.h>

#define HIGH 1
#define LOW 0
#define INPUT 0
#define OUTPUT 1
#define INPUT_PULLUP 2
#define A0 14
#define A1 15
#define A2 16
#define A3 17
#define A4 18
#define A5 19
#define LED_BUILTIN 13

typedef uint8_t byte;
typedef bool boolean;

void pinMode(int pin, int mode);
int digitalRead(int pin);
void digitalWrite(int pin, int val);
int analogRead(int pin);
unsigned long millis();
unsigned long micros();
void delay(unsigned long ms);
void delayMicroseconds(unsigned int us);
long map(long x, long in_min, long in_max, long out_min, long out_max);

template <class T> static inline T constrain(T x, T a, T b) { return x < a ? a : (x > b ? b : x); }
#ifndef min
#define min(a, b) ((a) < (b) ? (a) : (b))
#endif
#ifndef max
#define max(a, b) ((a) > (b) ? (a) : (b))
#endif

// 串口：只實現常用的 print／println 重載；按行記錄
class HardwareSerial {
 public:
  void begin(unsigned long) {}
  operator bool() const { return true; }
  int available() { return 0; }
  int read() { return -1; }
  size_t print(const char *s);
  size_t print(char c);
  size_t print(int v) { return print((long)v); }
  size_t print(unsigned int v) { return print((unsigned long)v); }
  size_t print(long v);
  size_t print(unsigned long v);
  size_t print(double v, int digits = 2);
  size_t println() { return print('\n'); }
  template <class T> size_t println(T v) { size_t n = print(v); return n + print('\n'); }
  size_t println(double v, int digits) { size_t n = print(v, digits); return n + print('\n'); }
};
extern HardwareSerial Serial;

void setup();
void loop();
