"""Hosted CSV review projection; reuse validators, never private app factories."""
from uuid import UUID
from fastapi import HTTPException, Request
from starlette.concurrency import run_in_threadpool
from bri.api import knowledge_metadata as contract
from bri.api.csv_intake import REVIEW_PREFIX, _NODE


def mount_csv_review(app,authorize,commands):
    async def invoke(request,operation,args,authority,*,read_only=False):
        row=await run_in_threadpool(commands.call,operation,args,tenant=authority.tenant,
                                    uid=authority.uid,read_only=read_only)
        if row is None or len(row)!=1:
            raise ValueError('Invalid hosted metadata receipt')
        return contract._found(row[0])

    @app.get(REVIEW_PREFIX)
    async def queue(request: Request):
        await contract.upload_body(request,0)
        authority=await authorize(request,None,'knowledge:review')
        data=await invoke(request,'csv_review_queue',(*contract.identity_args(authority),*request.state.csv_review_page),authority,read_only=True)
        contract._exact_keys(data,('items','next_cursor'))
        contract._require(type(data['items']) is list and len(data['items'])<=50)
        for item in data['items']:
            contract._exact_keys(item,('id','state','node_id','created_at'))
            contract._require(item['id'].startswith('csv:'))
            contract.uuid_exact(item['id'][4:])
        return contract._bounded(data)

    @app.get(REVIEW_PREFIX+'/{item_id}')
    async def detail(request: Request,item_id: str):
        await contract.upload_body(request,0)
        authority=await authorize(request,None,'knowledge:review')
        data=await invoke(request,'csv_review_detail',(*contract.identity_args(authority),UUID(item_id[4:]),request.state.csv_review_offset),authority,read_only=True)
        contract._exact_keys(data,('id','state','node_id','created_at','provenance','evidence','next_evidence_offset','history'))
        contract._require(data['id']==item_id)
        return contract._bounded(data)

    base=contract.BASE+'/csv/review/{job}'
    @app.get(base)
    async def metadata(request: Request,job: str):
        await contract.upload_body(request,0)
        authority=await authorize(request,None,'knowledge:review')
        data=await invoke(request,'csv_review_metadata_detail_v1',(*contract.identity_args(authority),contract.uuid_exact(job),0),authority,read_only=True)
        contract._exact_keys(data,('detail','proposed_metadata'))
        native=data['detail']
        contract._require(native['id']=='csv:'+job and native['state']=='proposed'
                          and type(native['node_id']) is str and _NODE.fullmatch(native['node_id']))
        proposed=data['proposed_metadata']
        if proposed is not None:
            proposed=contract._proposal(proposed,response=True)
        return contract._bounded({'job_id':job,'node_id':native['node_id'],'proposed_metadata':proposed})

    @app.post(base+'/decision')
    async def decision(request: Request,job: str):
        if request.headers.getlist('content-type')!=['application/json']:
            raise HTTPException(415,'Invalid governed metadata request')
        body=await contract._json_body(request)
        try:
            action,key,replacement=contract._action(body,initial=True)
        except ValueError:
            raise HTTPException(422,'Invalid governed metadata request') from None
        authority=await authorize(request,None,'knowledge:review')
        native_action={'approve':'approved','reject':'rejected'}[action]
        data=await invoke(request,'csv_review_metadata_v1',(*authority.args,contract.uuid_exact(job),native_action,
                           key,request.state.correlation,replacement),authority)
        contract._exact_keys(data,('job_id','decision','metadata_revision'))
        contract._require(data['job_id']==job and data['decision']==native_action)
        contract._require(data['metadata_revision'] is None or (action=='approve' and data['metadata_revision']=='1'))
        contract._require(replacement is None or data['metadata_revision']=='1')
        return contract._bounded({**data,'decision':action})


def mount_xlsx_review(app,authorize,commands):
    from bri.api.xlsx_governance import _Cursors,_item,_page
    cursors=_Cursors()

    async def invoke(request,operation,args,authority,*,read_only=False):
        row=await run_in_threadpool(commands.call,operation,args,tenant=authority.tenant,
                                    uid=authority.uid,read_only=read_only)
        if row is None or len(row)!=1:
            raise ValueError('Invalid hosted metadata receipt')
        return contract._found(row[0])

    @app.get('/v1/knowledge/proposals/xlsx')
    async def queue(request: Request):
        await contract.upload_body(request,0)
        authority=await authorize(request,None,'knowledge:review')
        params=request.state.xlsx_params
        limit=int(params.get(b'limit',b'20'))
        args=contract.identity_args(authority)
        binding=(*args,'queue',limit)
        after=cursors.read(params,binding)
        data=await invoke(request,'xlsx_review_queue',(*args,after,limit+1),authority,read_only=True)
        contract._require(type(data) is list and len(data)<=limit+1)
        items=[]; last=after
        for entry in data:
            job,item=_item(entry)
            contract._require(last is None or job>last)
            if len(items)==limit:
                break
            items.append(item); last=job
        return contract._bounded({'items':items,'next_cursor':cursors.issue(binding,last) if len(data)>limit else None})

    @app.get('/v1/knowledge/proposals/xlsx/{item_id}')
    async def detail(request: Request,item_id: str):
        await contract.upload_body(request,0)
        authority=await authorize(request,None,'knowledge:review')
        job=UUID(item_id[5:]); args=contract.identity_args(authority)
        binding=(*args,'review-detail',job)
        position=cursors.read(request.state.xlsx_params,binding) or 0
        data=await invoke(request,'xlsx_review_detail',(*args,job),authority,read_only=True)
        found,result=_item(data)
        contract._require(found==job)
        return _page(data,position,binding,cursors,result)

    base=contract.BASE+'/xlsx/review/{job}'
    @app.get(base)
    async def metadata(request: Request,job: str):
        await contract.upload_body(request,0)
        authority=await authorize(request,None,'knowledge:review')
        data=await invoke(request,'xlsx_review_metadata_detail_v1',(*contract.identity_args(authority),contract.uuid_exact(job)),authority,read_only=True)
        contract._exact_keys(data,('detail','proposed_metadata'))
        native=data['detail']
        contract._require(native['job_id']==job and native['state']=='proposed'
                          and type(native['node_id']) is str and _NODE.fullmatch(native['node_id']))
        proposed=data['proposed_metadata']
        if proposed is not None:
            proposed=contract._proposal(proposed,response=True)
        return contract._bounded({'job_id':job,'node_id':native['node_id'],'proposed_metadata':proposed})

    @app.post(base+'/decision')
    async def decision(request: Request,job: str):
        if request.headers.getlist('content-type')!=['application/json']:
            raise HTTPException(415,'Invalid governed metadata request')
        body=await contract._json_body(request)
        try:
            action,key,replacement=contract._action(body,initial=True)
        except ValueError:
            raise HTTPException(422,'Invalid governed metadata request') from None
        authority=await authorize(request,None,'knowledge:review')
        data=await invoke(request,'xlsx_review_metadata_v1',(*contract.identity_args(authority),contract.uuid_exact(job),action,
                           key,request.state.correlation,replacement),authority)
        contract._exact_keys(data,('job_id','decision','metadata_revision'))
        contract._require(data['job_id']==job and data['decision']==action)
        contract._require(data['metadata_revision'] is None or (action=='approve' and data['metadata_revision']=='1'))
        contract._require(replacement is None or data['metadata_revision']=='1')
        return contract._bounded(data)


def mount_catalogue_admin(app,authorize,commands):
    from fastapi import Response
    base=contract.BASE+'/catalogue/admin'

    async def invoke(request,operation,tail=(),*,read_only=False):
        authority=await authorize(request,None,'classification:catalogue:manage')
        row=await run_in_threadpool(commands.call,operation,(*contract.identity_args(authority),*tail),
                                    tenant=authority.tenant,uid=authority.uid,read_only=read_only)
        if row is None or len(row)!=1:
            raise ValueError('Invalid hosted catalogue receipt')
        return row[0]

    @app.get(base)
    async def entries(request: Request):
        await contract.upload_body(request,0)
        data=await invoke(request,'classification_admin_list',(None,'admin'),read_only=True)
        contract._require(type(data) is list)
        for item in data:
            contract._exact_keys(item,('category_id','category_label','classification_id','label','description','retired'))
            contract._class_id(item['category_id']); contract._class_id(item['classification_id'])
            contract._text(item['category_label'],160); contract._text(item['label'],160)
            if item['description'] is not None:
                contract._text(item['description'],2048,empty=True)
            contract._require(type(item['retired']) is bool)
        return contract._bounded(data)

    async def maintain(request,operation):
        if request.headers.getlist('content-type')!=['application/json']:
            raise HTTPException(415,'Invalid governed metadata request')
        body=await contract._json_body(request)
        fields=contract._ADMIN_FIELDS[operation]
        try:
            contract._exact_keys(body,fields)
            for field in fields:
                value=body[field]
                if field.endswith('_id'):
                    contract._class_id(value)
                elif field=='label':
                    contract._text(value,160)
                elif value is not None:
                    contract._text(value,2048,empty=True)
        except ValueError:
            raise HTTPException(422,'Invalid governed metadata request') from None
        result=await invoke(request,'classification_catalogue_'+operation,tuple(body[f] for f in fields))
        contract._require(result=='')
        return Response(status_code=204)

    @app.post(base+'/seed',status_code=204)
    async def seed(request: Request):
        return await maintain(request,'seed')

    @app.post(base+'/create',status_code=204)
    async def create(request: Request):
        return await maintain(request,'create')

