import ast
import operator as op
from fastapi import FastAPI
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

# LangChain imports
from langchain_community.llms import Ollama
from langchain.agents import Tool, initialize_agent

# -------- Safe math evaluator ----------
_ALLOWED_OPERATORS = {
    ast.Add: op.add,
    ast.Sub: op.sub,
    ast.Mult: op.mul,
    ast.Div: op.truediv,
    ast.Pow: op.pow,
    ast.USub: op.neg,
}

def safe_eval_expr(expr: str):
    def _eval(node):
        if isinstance(node, ast.Constant):
            if isinstance(node.value, (int, float)):
                return node.value
            raise ValueError("Only numeric literals are allowed")
        if isinstance(node, ast.BinOp):
            left = _eval(node.left)
            right = _eval(node.right)
            op_type = type(node.op)
            if op_type in _ALLOWED_OPERATORS:
                return _ALLOWED_OPERATORS[op_type](left, right)
            raise ValueError(f"Operator {op_type} not allowed")
        if isinstance(node, ast.UnaryOp):
            op_type = type(node.op)
            if op_type in _ALLOWED_OPERATORS:
                return _ALLOWED_OPERATORS[op_type](_eval(node.operand))
            raise ValueError(f"Unary operator {op_type} not allowed")
        raise ValueError(f"Unsupported expression: {type(node)}")

    tree = ast.parse(expr, mode="eval").body
    return _eval(tree)

def calc_tool(input_str: str) -> str:
    try:
        result = safe_eval_expr(input_str)
        return str(result)
    except Exception as e:
        return f"error: {e}"

# LangChain Tool
calc = Tool(
    name="calculator",
    func=calc_tool,
    description="Use for simple arithmetic. Input should be a numeric expression like '12 * (3+4)'."
)

# -------- Use Ollama model --------
# You can change to "mistral" or "llama2" if pulled
llm = Ollama(model="gemma:2b", base_url="http://host.docker.internal:11434")


agent = initialize_agent(
    [calc],
    llm,
    agent="zero-shot-react-description",
    verbose=True,
    handle_parsing_errors=True,  # prevents crash on messy outputs
)

# -------- FastAPI --------
app = FastAPI(title="Mini Agent API (Ollama)")

class Query(BaseModel):
    text: str

@app.get("/health")
async def health():
    return {"status": "ok"}

@app.post("/query")
async def query(q: Query):
    try:
        # ✅ use .invoke() instead of .run() (no deprecation warning)
        response = await run_in_threadpool(agent.invoke, q.text)
    except Exception as exc:
        return {"error": str(exc)}
    return {"response": response}
