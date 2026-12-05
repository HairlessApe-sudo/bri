"""Explicit default-off A13 CSV-only reads; no unified retrieval or publication."""
from uuid import UUID
from fastapi import HTTPException,Query,Request,Response
from starlette.concurrency import run_in_threadpool

from bri.access.policy import Resource,is_authorized
from bri.api.app import (KnowledgeRecordResponse,KnowledgeSearchResponse,SourceReferenceResponse,
    _knowledge_item,_record_response,_source_response,_citation_response)
from bri.api.csv_intake import (_a13_csv_preview,_A13_LIST_MAX_ITEMS,_A13_LIST_MAX_BYTES,_A13_LIST_TRUNCATED)
from bri.api.knowledge_metadata import identity_args
from bri.knowledge.csv_questions import answer_csv_question


def mount_csv_reads(app,authorize,commands):
    async def published(request):
        from bri.api.knowledge_metadata import upload_body
        await upload_body(request,0)
        authority=await authorize(request,None,'knowledge:read')
        rows=await run_in_threadpool(commands.call,'csv_read_published',identity_args(authority),
            tenant=authority.tenant,uid=authority.uid,read_only=True,many=True)
        # Same full-content integrity/provenance conversion and exact permission
        # filter as accepted A13. Never combine with legacy/XLSX search rows.
        items=tuple(_knowledge_item(row,governed_csv=True) for row in rows
                    if is_authorized(authority.principal,'knowledge:read',Resource(row[1],row[2])))
        return authority.principal,items

    @app.get('/v1/knowledge',response_model=list[KnowledgeRecordResponse])
    async def listing(request: Request):
        _,items=await published(request)
        encoded=[]; size=2
        for item in items[:_A13_LIST_MAX_ITEMS]:
            record=_record_response(item)
            record.content=_a13_csv_preview(item.content)
            entry=record.model_dump_json().encode('utf-8')
            size+=len(entry)+bool(encoded)
            if size>_A13_LIST_MAX_BYTES:
                break
            encoded.append(entry)
        return Response(b'['+b','.join(encoded)+b']',media_type='application/json',headers={
            _A13_LIST_TRUNCATED:'true' if len(encoded)<len(items) else 'false'})

    @app.get('/v1/knowledge/search',response_model=KnowledgeSearchResponse)
    async def search(request: Request,q: str=Query(min_length=1,max_length=512)):
        principal,items=await published(request)
        result=await run_in_threadpool(answer_csv_question,principal,q,items)
        return KnowledgeSearchResponse(status=result.status,answer=result.answer,
                                       citations=[_citation_response(c) for c in result.citations])

    @app.get('/v1/knowledge/{record_id}',response_model=KnowledgeRecordResponse)
    async def detail(request: Request,record_id: str):
        _,items=await published(request)
        for item in items:
            if item.record_id==record_id:
                return _record_response(item)
        raise HTTPException(404,'Knowledge record not found')

    @app.get('/v1/sources/{record_id}',response_model=SourceReferenceResponse)
    async def source(request: Request,record_id: str):
        _,items=await published(request)
        for item in items:
            if item.record_id==record_id:
                return _source_response(item)
        raise HTTPException(404,'Source reference not found')
