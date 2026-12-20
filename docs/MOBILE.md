# Android 和 iOS

App 用 [Capacitor](https://capacitorjs.com) 把 `app/web` 的网页打包进去，接口连到构建时指定的网站。需要 Node 24。

```bash
cd app/web && npm ci
cd ../mobile && npm ci
API_ORIGIN=https://你的网站 npm run web    # 不写就连官方站
```

**Android**（JDK 21、Android SDK 37）

```bash
npx cap sync android
cd android && ./gradlew assembleDebug
# 安装包：app/build/outputs/apk/debug/app-debug.apk
```

**iOS**（需要 Mac 和 Xcode）

```bash
npx cap sync ios
npx cap open ios
```

装到真机或上架，要在 Xcode 里选自己的开发者团队。没有 Mac 时，可以用仓库 Actions 里的 `App` 流程检查能否编译。

发布自己的版本前，请改掉 `capacitor.config.json`、`android/app/build.gradle` 和 Xcode 里的应用编号，并换上自己的名称和图标（见 [TRADEMARKS.md](../TRADEMARKS.md)）。
