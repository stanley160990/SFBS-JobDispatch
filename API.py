from uuid import uuid4
from typing import Dict, Literal
from lib.Connection import Connection
from lib.Settings import settings

from fastapi import FastAPI, File, Form, HTTPException, UploadFile, Security, status
from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware

from fastapi.security import APIKeyHeader

import datetime
import pyotp


# API Definition

# Job Sent
# POST -> /job/ 
#   - user_id
#   - Zip Files
#   R: job_id
# GET -> /job/{job_id}
#   R: status(running|finish|error), message(error_message|oke)
# UPDATE -> /job
#   - action (cancle|stop|remove)
#   - job_id

# main.py
app = FastAPI(title="Simple Job API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["GET","POST","PUT","DELETE"],
    allow_headers=["Authorization","Content-Type","X-API-Key"],
)


Status = Literal["update", "finish", "error"]

# storage sederhana (in-memory)
jobs: Dict[str, dict] = {}


VALID_API_KEYS = {
    "abc123": "service-A",
    "xyz789": "service-B",
}

api_key_header = APIKeyHeader(
    name="X-API-Key",
    auto_error=False
)

def require_api_key(api_key: str = Security(api_key_header)):
    if not api_key or api_key not in VALID_API_KEYS:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API Key"
        )
    return VALID_API_KEYS[api_key]  # return client name

class JobUpdate(BaseModel):
    action: str
    job_id: str
    user_id: str
    kind: str


@app.post("/job/")
async def create_job(user_id: str = Form(...),zip_file: UploadFile = File(...), kind: str = Form(...), dockerimage: str = Form(...), client: str = Security(require_api_key)):
    # validasi paling sederhana
    if not zip_file.filename.lower().endswith(".zip"):
        raise HTTPException(status_code=400, detail="zip_file harus .zip")

    job_id = str(uuid4())

    rcon = Connection(settings.REDIS_HOST, settings.REDIS_PORT, settings.REDIS_PASSWORD).redis_connect()
    job_value = {'user_id': user_id, 'pid': 0, 'file_location':'', 'kind':kind, 'dockerimage': dockerimage}
    

    # 1. setting jobs
    rcon.hmset(job_id, job_value)
    # 1.1. Add Job to Users
    rcon.sadd(user_id,job_id)
    # 2. Assign job_id to queue users
    user_job_queue_key = user_id + ":queue"
    rcon.sadd(user_job_queue_key, job_id)
    
    # 3. Queue The Job to Systems
    queue_job_key = str(datetime.datetime.now(datetime.timezone.utc)) + "|" + job_id
    rcon.sadd("queue_job", queue_job_key)

    return {"job_id": job_id}


@app.get("/job/{job_id}")
def get_job(job_id: str, client: str = Security(require_api_key)):
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job_id tidak ditemukan")



    return {"status": job["status"], "message": job["message"]}


# --------------------------------------------------------------------- AGENT Communication -----------------------------------------------------------

@app.get("/agent/job")
def agent_get_job():
    rcon = Connection(settings.REDIS_HOST, settings.REDIS_PORT, settings.REDIS_PASSWORD).redis_connect()

    jobs_data = rcon.smembers("queue_job")

    return_data = []
    for job in sorted(jobs_data):
        job_key = job.split("|")[1]
        job_data = rcon.hgetall(job_key)
        job_data['job_id'] = job_key

        return_data.append(job_data)


    return {"desc":"Jobs Data", "desc_id":1, "data":return_data}
@app.put("/agent/job")
def agent_put_job(data: JobUpdate):
    rcon = Connection(settings.REDIS_HOST, settings.REDIS_PORT, settings.REDIS_PASSWORD).redis_connect()
    if data.action == 'update':
        # update running jobs
        if data.kind == 'run_job':
            user_job_queue_key = data.user_id + ":queue"
            user_job_run_key = data.user_id + ":running" 
            rcon.srem(user_job_queue_key, data.job_id)
            rcon.sadd(user_job_run_key, data.job_id)
        elif data.kind == "done_job":
            user_job_run_key = data.user_id + ":running" 
            user_job_done_key = data.user_id + ":done"
            rcon.srem(user_job_run_key, data.job_id)
            rcon.sadd(user_job_done_key, data.job_id)
    if data.action == 'kill':
        user_job_queue_key = data.user_id + ":queue"
        user_job_run_key = data.user_id + ":running" 
        rcon.srem(user_job_queue_key, data.job_id)

    
    return {"message": "Data " + data.kind + " Berhasil di Update"}

