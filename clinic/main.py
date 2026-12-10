"""
API FastAPI complète pour la génération de processus BPMN
- Parser WinDev
- Flowcharts Graphviz
- BPMN depuis documents
- Enrichissement IA
- Image vers Table1Row[] (nouveau flux simplifié)
- DOT to Table avec enrichissement Gemini intégré
- Découverte et génération multi-documents (PDF + Images)  ← NOUVEAU
"""

import os, sys, ssl
if sys.platform == "win32" and os.getenv("IS_PRODUCTION", "false").lower() != "true":
    # Avast/Kaspersky MITM proxy replaces TLS certs — disable verify in dev
    _orig_ctx = ssl.create_default_context
    def _no_verify_ctx(*a, **kw):
        ctx = _orig_ctx(*a, **kw)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx
    ssl.create_default_context = _no_verify_ctx

from fastapi import FastAPI
from manager.processing_level import ProcessingLevel, processing_level_scope
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from datetime import datetime
import logging
import os


logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


from config import API_CONFIG, CORS_CONFIG, IS_PRODUCTION, FRONTEND_URL, GOOGLE_API_KEY
from routers import (
    parser, windev_flowchart, bpmn,
    dot_to_table, cobol_flowchart,
    doc_router, stt, interface_router, revision_router, chat_router,
    orchestration_router, irritants_router, orchestration_tasks_router,
    analysis_router, taxonomy_router, campaigns_router, reports_router, corrections_router,
    workspace_router, specifications_router, tools_router, jira_router, bian_scenarios_router,
    studio_router, demo_files_router, conversations_router, projects_router, versions_router,
    account_router, organisation_router, platform_router, circuit_router, inbox_router,
    save_target_router
)
from manager import access_control


# ✅ NOUVEAUX ROUTERS
from routers import process_discovery, process_generation

app = FastAPI(
    title="BPMN Process Generator API",
    description="API complète pour la génération et l'analyse de processus BPMN",
    version="4.0.0",
    # Documentation interactive : pas en production (elle décrit toute la surface d'attaque)
    docs_url=None if IS_PRODUCTION else "/docs",
    redoc_url=None if IS_PRODUCTION else "/redoc",
    openapi_url=None if IS_PRODUCTION else "/openapi.json",
)

@app.middleware("http")
async def studio_processing_level(request, call_next):
    raw_level = request.headers.get("X-Processing-Level")
    try:
        level = ProcessingLevel(raw_level) if raw_level is not None else None
    except ValueError:
        return JSONResponse(
            status_code=422,
            content={"detail": "Niveau de traitement invalide (fast, normal, deep)."},
        )
    # Le contexte est isolé, y compris pour les processors partagés et to_thread.
    with processing_level_scope(level):
        return await call_next(request)


# Requête sur une donnée d'organisation sans organisation (ou vers une autre) : 403.
from database.org_scope import OrgScopeError  # noqa: E402


@app.exception_handler(OrgScopeError)
async def org_scope_error(_request, exc: OrgScopeError):
    logger.warning(f"Cloisonnement : {exc}")
    return access_denials.response("pas_membre")


# Refus d'accès des routeurs : le texte reste dans « detail », le code stable s'y ajoute.
from manager import access_denials  # noqa: E402


@app.exception_handler(access_denials.AccessDenied)
async def access_denied(_request, exc: access_denials.AccessDenied):
    return access_denials.response(exc.code)


# Contrôle d'accès (manager/access_control.py) : entre le niveau de traitement et CORS.
app.middleware("http")(access_control.middleware)

# CORS en DERNIER = couche la plus externe : les refus 401/403/422 portent aussi les
# en-têtes CORS, sinon le navigateur les montre comme des erreurs réseau.
app.add_middleware(
    CORSMiddleware,
    **CORS_CONFIG
)


@app.on_event("startup")
async def startup_event():
    logger.info("=" * 60)
    logger.info("🚀 BPMN Process Generator API Started")
    logger.info(f"📦 Version: 4.0.0")
    logger.info(f"🌍 Environment: {'PRODUCTION' if IS_PRODUCTION else 'DEVELOPMENT'}")
    logger.info(f"🔗 Frontend URL: {FRONTEND_URL}")
    logger.info(f"🔑 Google API Key: {'✅ Configured' if GOOGLE_API_KEY else '❌ Missing'}")
    mode = access_control.auth_mode()
    logger.info(f"🔒 Contrôle d'accès : {mode}")
    if mode != "enforce":
        logger.warning("⚠️ AUTH_MODE n'est pas « enforce » : les accès non autorisés sont seulement journalisés.")
    logger.info("=" * 60)

# Routers existants
app.include_router(parser.router)
app.include_router(windev_flowchart.router)
app.include_router(cobol_flowchart.router)
app.include_router(bpmn.router)
app.include_router(dot_to_table.router)
app.include_router(irritants_router.router)

app.include_router(stt.router)
app.include_router(doc_router.router)
app.include_router(interface_router.router)
app.include_router(revision_router.router)
# ✅ NOUVEAUX ROUTERS — Découverte et Génération multi-docs
app.include_router(process_discovery.router)
app.include_router(process_generation.router)
app.include_router(chat_router.router)  # Router pour le chat (sessions + messages)
app.include_router(orchestration_router.router)
app.include_router(orchestration_tasks_router.router)
app.include_router(analysis_router.router)
app.include_router(taxonomy_router.router)
app.include_router(campaigns_router.router)
app.include_router(reports_router.router)
app.include_router(corrections_router.router)
app.include_router(workspace_router.router)
app.include_router(specifications_router.router)
app.include_router(tools_router.router)
app.include_router(jira_router.router)
app.include_router(bian_scenarios_router.router)
app.include_router(studio_router.router)
app.include_router(demo_files_router.router)
app.include_router(conversations_router.router)
app.include_router(projects_router.router)
app.include_router(versions_router.router)
app.include_router(account_router.router)
app.include_router(organisation_router.router)
app.include_router(organisation_router.invitations_router)
app.include_router(platform_router.router)
app.include_router(circuit_router.router)
app.include_router(save_target_router.router)
app.include_router(inbox_router.router)

@app.head("/")
async def head_root():
    return JSONResponse(content={}, status_code=200)


@app.get("/")
async def root():
    return {"service": "BPMN Process Generator API", "status": "ok", "health": "/health"}


@app.head("/health")
async def head_health():
    return JSONResponse(content={}, status_code=200)


@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "timestamp": datetime.now().isoformat(),
        "version": "4.0.0",
        "environment": "production" if IS_PRODUCTION else "development",
        "frontend_url": FRONTEND_URL,
        "google_api": "configured" if GOOGLE_API_KEY else "missing",
        "service": "BPMN Process Generator API",
        "modules": {
            "parser": "active",
            "flowchart_generator": "active",
            "bpmn_generator": "active",
            "dot_to_table_converter": "active",
            "process_discovery": "active ✨",       # ← NOUVEAU
            "process_generation": "active ✨"        # ← NOUVEAU
        }
    }


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", 8002))
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="info")
