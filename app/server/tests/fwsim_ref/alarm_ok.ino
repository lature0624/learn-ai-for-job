// 參考答案：傳感器報警（測試用）
int hi = 0, lo = 0, n = 0; bool on = false; int buf[10];
void setup() { Serial.begin(115200); pinMode(13, OUTPUT); digitalWrite(13, LOW); Serial.println("READY"); }
void loop() {
  int v = analogRead(A0);
  hi = v > 700 ? hi + 1 : 0; lo = v < 650 ? lo + 1 : 0;
  if (!on && hi >= 3) { on = true; lo = 0; digitalWrite(13, HIGH); Serial.println("ALARM ON"); }
  else if (on && lo >= 3) { on = false; hi = 0; digitalWrite(13, LOW); Serial.println("ALARM OFF"); }
  buf[n % 10] = v; n++;
  if (n % 10 == 0) { long s = 0; for (int i = 0; i < 10; i++) s += buf[i]; Serial.print("AVG "); Serial.println(s / 10); }
  delay(100);
}
