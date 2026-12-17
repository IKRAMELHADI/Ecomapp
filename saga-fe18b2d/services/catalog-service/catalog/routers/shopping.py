from fastapi import APIRouter, Request

from catalog.services import shopping

router = APIRouter()


@router.post("/assistant/shopping")
async def shop(request: Request, query: shopping.ShoppingRequest):
    return await shopping.answer(request.app.state, query)
