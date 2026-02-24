# 把 att 推到 GitHub（两步）

## 第 1 步：在浏览器里建仓库（约 30 秒）

1. 打开：**https://github.com/new?name=att**
2. 确认仓库名是 **att**，选 **Public**
3. **不要**勾选 “Add a README” / “Add .gitignore” / “License”
4. 点绿色按钮 **Create repository**

## 第 2 步：在终端推送

建好仓库后，在项目目录执行：

```bash
cd /Users/heng/att
git push -u origin main
```

如需登录，按提示在浏览器里用 **ZhouHeng112** 账号登录即可。

---

推送成功后，代码会出现在：**https://github.com/ZhouHeng112/att**
