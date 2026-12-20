// 參考答案：按鍵狀態機（測試用，millis 輪詢寫法）
int mode = 0; const char *names[] = {"OFF", "SLOW", "FAST"};
int raw = HIGH, stable = HIGH; unsigned long rawAt = 0, pressAt = 0, blinkAt = 0; int led = LOW;
void setMode(int m, unsigned long now) {
  if (m == mode) return;
  mode = m; Serial.print("MODE "); Serial.println(names[m]);
  led = m ? HIGH : LOW; digitalWrite(13, led); blinkAt = now;
}
void setup() { Serial.begin(115200); pinMode(2, INPUT_PULLUP); pinMode(13, OUTPUT); digitalWrite(13, LOW); Serial.println("MODE OFF"); }
void loop() {
  unsigned long now = millis();
  int r = digitalRead(2);
  if (r != raw) { raw = r; rawAt = now; }
  if (raw != stable && now - rawAt >= 30) {
    stable = raw;
    if (stable == LOW) pressAt = now;
    else { unsigned long held = now - pressAt; setMode(held >= 800 ? 0 : (mode + 1) % 3, now); }
  }
  if (mode) { unsigned long per = mode == 1 ? 500 : 100; if (now - blinkAt >= per) { blinkAt += per; led = !led; digitalWrite(13, led); } }
  delay(1);
}
