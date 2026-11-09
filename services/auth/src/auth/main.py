from fastapi import FastAPI

app = FastAPI()

@app.get("/api/v1/auth/")
async def liveness():
    return {"status": "ok"}