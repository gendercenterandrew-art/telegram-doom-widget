FROM python:3.12-slim
WORKDIR /app
COPY . /app
ENV PORT=8766
EXPOSE 8766
# One container = game server (№1/№2/private) + your bot, auto-restarted
# by start.py. Put BOT_TOKEN/GAME_URL/VOICE_CHAT_URL in .env (compose).
CMD ["python3", "start.py"]
