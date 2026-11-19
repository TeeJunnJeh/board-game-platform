# 棋类对战平台

面向对象技术与应用课程大作业。在控制台里进行五子棋和围棋的双人对战。

## 运行

需要 Python 3.10 或以上，不依赖第三方库。

```
python main.py
```

运行测试

```
python -m unittest discover -s tests -v
```

## 目录

```
gameplatform/   平台后端，负责棋局状态和规则判断
client/         控制台客户端，负责读指令、显示界面
tests/          单元测试
docs/           设计文档
```
