"""Response types shared by the standalone API and demo."""
from typing import Literal
from advisor import Proposal
from simulation import Strategy,Strict


class Site(Strict):
    id:int
    name:str
    used:int
    capacity:int


class Stock(Strict):
    product:int
    physical:int
    reserved:int
    free:int


class CapturedStock(Stock):
    site:int


class Snapshot(Strict):
    snapshot:str
    captured:str
    source:Literal["synthetic","inventory"]
    synthetic:bool
    products:dict[int,str]
    sites:list[Site]
    stock:list[CapturedStock]
    weights:dict[str,float]
    threshold:float


class Balance(Stock):
    critical:bool
    served:int
    received:int


class Node(Strict):
    id:int
    offline:bool
    flow:int
    received:int
    free:int
    physical:int
    cells:list[Balance]
    used:int
    utilization:float


class Totals(Strict):
    requests:int
    filled:int
    wanted:int
    served:int
    received:int
    lost:int
    ruptures:int
    crossings:int


class Frame(Totals):
    day:int
    nodes:list[Node]
    today:Totals
    first:int|None
    physical:int
    free:int
    accessible:int
    refused:int
    missing:int
    rate:float|None
    cv:float|None


class Result(Strict):
    strategy:Strategy
    sequence:str
    days:list[Frame]


class Comparison(Strict):
    normal:Result
    strategies:list[Result]


class Verified(Proposal):
    result:Result
    extra:int
    actual_delta:int
    gain:int
    ruptures_delta:int


class Analysis(Strict):
    mode:Literal["LLM","rules"]
    diagnostic:Literal["PEAK","OUTAGE","SHORTAGE","FRAGMENTATION","STABLE"]
    ranked:list[Verified]
