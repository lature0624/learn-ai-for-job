# Transkill

**Prove you can work with AI, on real tasks.**

[中文](README.md) · [Live site](https://gohk.work) · [Contributing](CONTRIBUTING.md) · [License](LICENSE)

> [!IMPORTANT]
> **Commercial use in mainland China, Hong Kong and Macao is prohibited.** Personal study, research, classroom teaching and charitable use are free.
> For commercial use in these regions, get written permission first: wuyouxinxi@gmail.com. See [LICENSE](LICENSE).

## What it does

AI handles more and more of the middle of a job. Employers need people who can clarify the request, spot what AI got wrong, and own the decision. Transkill trains and tests exactly that:

1. **You** ask the client the right questions
2. **Your AI** reads the files and produces the result
3. **You** review it, catch mistakes and decide

It tests the person, not the model. You connect your own AI tool over MCP, and the platform never sees your model keys.

It has 7 career routes, 68 skills and more than 800 questions, on web, Android and iOS. The interface is currently in Chinese; help with translation is welcome.

## Run it

```bash
git clone https://github.com/lature0624/learn-ai-for-job.git transkill
cd transkill
docker compose up -d --build
```

Open <http://localhost:8080> and sign in with any mainland China mobile number. No SMS is sent; read the code with:

```bash
docker compose exec api tail -n 1 /data/sms_dev.log
```

The goal page uses made-up sample jobs and salaries; no real job data is included.

No model key is needed for program-graded questions. For AI-graded work, copy `.env.example` to `.env` and add your own key.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Issues and pull requests in English or Chinese are both fine.

## License

[Transkill Community License 1.0](LICENSE). The source is public and free to use, modify and share, with the regional commercial restriction above. Because of that restriction it is **not** an OSI-approved open source license.

Third-party questions and assets keep their own licences; see [NOTICE](NOTICE).
