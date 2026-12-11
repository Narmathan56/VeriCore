from pydantic  import BaseModel
from fastapi import FastAPI, HTTPException
import json
import os 
from pathlib import Path
from Mathematical_Vericore import validate_solution, compute_ground_truth
from Services.prompt_router import build_tutor_prompt
from Services.Load_Model import stream_tutor

app = FastAPI()
ENABLE_BENCHMARKS = os.getenv("ENABLE_BENCHMARKS", "false").strip().lower() == "true"


class VerifyRequest(BaseModel):
    case_id: str
if ENABLE_BENCHMARKS:
   dataset_path = (
    Path(__file__).resolve().parent
    / "benchmarks"
    / "advanced_integral_checks.json"
    )


   responses_path = (
       Path(__file__).resolve().parent
       / "benchmarks"
       / "advanced_integral_checks_responses.jsonl"
    )

   responses_by_id = {}

   for line in responses_path.read_text(encoding="utf-8").splitlines():
      if line.strip():
        record = json.loads(line)
        responses_by_id[record["id"]] = record

   cases = json.loads(dataset_path.read_text(encoding="utf-8"))
   cases_by_id = {case["id"]: case for case in cases}
   @app.post("/verify") #app.post is  connect post request at /verify  to the function
   def verify(request: VerifyRequest): #thisf function validate the request with verifyRequest
      case = cases_by_id.get(request.case_id)
      if case is None:
        raise HTTPException(status_code=404, detail="Case not found")

      response = responses_by_id.get(request.case_id)

      if response is None:
       raise HTTPException(
        status_code=404,
        detail="Saved model response not found",
    )
      try:
        model_output = json.loads(response["raw_response"])
      except json.JSONDecodeError:
       return {
        "id": case["id"],
        "question": case["question"],
        "source": "saved_response",
        "verification": {
            "status": "invalid",
            "reason": "Saved model response is empty or malformed JSON",
        },
    }
      truth = compute_ground_truth(question=case["question"], integral_data=case.get("integral"), )
      verification = validate_solution(problem =case["question"], data= model_output, truth=truth,)
      return {"id": case["id"], "question": case["question"], "integral": case["integral"],"source":"Saved_response", "raw_response":response["raw_response"], "reference_answer": truth.get("answer"), "verification": verification}

class SolveRequest(BaseModel):
    question: str 
   
@app.post("/solve")
def solve(request:SolveRequest):
    result=compute_ground_truth(request.question)
    if result["status"]=="unverified":
       return{"question":request.question,"status":"unverified", "message":"Verification wasn't possible"}
    prompt=build_tutor_prompt(request.question, result["answer"])
    Chunks=stream_tutor(prompt)
    String = "".join(Chunks) #combine all chunks
    try:
        model_output = json.loads(String)#get the model output
    except json.JSONDecodeError:# return any malformed responses
           return {
          
            "question": request.question,
            "source": "Live_Response",
            "verification": {
                "status": "invalid",
                "reason": " model response is empty or malformed JSON",
            },
        }
    verification = validate_solution(request.question, data= model_output, truth=result)
    if verification["status"]=="invalid":
       return {
          "question":request.question,
           "model_response":model_output,
           "truth":result,
           "message":"Mathematical Error Exists"

       }
    
    return {"question":request.question, "data":model_output,"source":"Live_response", "raw_response":String, "reference_answer":result, "verification": verification}
       
  
       
    
    



