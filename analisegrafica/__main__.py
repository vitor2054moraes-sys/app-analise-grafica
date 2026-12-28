"""Linha de comando do Análise Gráfica.

  python -m analisegrafica analisar PETR4.SA AAPL [--abrir] [--sem-noticias] [--sem-finra]
  python -m analisegrafica varrer                 (usa [lista] do config.toml)
  python -m analisegrafica validar                (refaz os testes de poder preditivo)
"""
from __future__ import annotations

import argparse
import sys
import time
import warnings
import webbrowser
from pathlib import Path

warnings.filterwarnings("ignore")

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def _alertas_com_o_app_fechado() -> list[str]:
    """Sessão 26: com os alertas por e-mail LIGADOS, a tarefa do Windows (a cada 30 min) também confere os alertas e os
    rastreadores salvos e manda o e-mail — assim eles chegam com o app fechado. Desligado: não faz nada (nem consulta a
    rede). O app aberto e a tarefa juntos não duplicam nada (um aviso por dia no banco; reserva antes do envio).
    Sessão 27: "ligado" = os alertas do administrador OU algum cliente com o envio ligado e confirmado."""
    import logging

    from . import alertas_email
    if not alertas_email.algum_destino():
        return []
    from .api import servicos_alertas, servicos_rastreador
    log = logging.getLogger(__name__)
    for nome, passo in (("alertas", servicos_alertas.avaliar_uma_vez), ("rastreadores", servicos_rastreador.avaliar_salvos)):
        try:
            passo()
        except Exception:  # noqa: BLE001 — fonte fora: a próxima volta tenta de novo
            log.exception("avaliação de %s (tarefa do Windows) falhou", nome)
    try:
        r = alertas_email.enviar_pendentes()
    except Exception:  # noqa: BLE001
        log.exception("alertas por e-mail (tarefa do Windows) falhou")
        return []
    return [f"alertas por e-mail ({r['enviados']})"] if r.get("enviados") else []


def _analisar_um(tk: str, cfg: dict, args) -> dict | None:
    from . import pipeline
    from .relatorio import bilhete, html
    from .relatorio.fmt import pct

    t0 = time.time()
    print(f"[{tk}] analisando...", flush=True)
    try:
        R = pipeline.analisar(tk, cfg, noticias=not args.sem_noticias, finra_on=not args.sem_finra, debug=args.debug)
    except Exception as e:  # noqa: BLE001
        print(f"[{tk}] FALHOU: {e}")
        return None
    raiz = cfg["_raiz"]
    dia = R["niveis"]["data"].strftime("%Y-%m-%d")
    nome = tk.replace(".", "_")
    rel = html.gerar(R, raiz / cfg["geral"]["pasta_saida"] / f"{dia}_{nome}.html")
    bil = bilhete.gerar(R, raiz / cfg["geral"]["pasta_bilhetes"] / f"{dia}_{nome}.md", rel)
    n = R["niveis"]
    print(f"[{tk}] ok em {time.time() - t0:.0f}s · tendência {'alta' if n['direcao'] == 1 else 'baixa'} · fluxo 5d {pct(n['fluxo_5d'], 0, True)} · "
          f"sinais {n['placar']}/5")
    print(f"      relatório: {rel}\n      bilhete:   {bil}")
    for a in R["avisos"]:
        print(f"      aviso: {a}")
    if args.abrir:
        webbrowser.open(rel.as_uri())
    return R


def main(argv: list[str] | None = None) -> int:
    from . import config

    p = argparse.ArgumentParser(prog="analisegrafica", description="Análise Gráfica — rastreio de fluxo de grande capital e exaustão de tendência")
    sub = p.add_subparsers(dest="cmd", required=True)
    s_app = sub.add_parser("app", help="sobe o app web (API + interface) em http://127.0.0.1:PORTA")
    s_app.add_argument("--porta", type=int, default=8765)
    s_app.add_argument("--sem-abrir", action="store_true", help="não abre o navegador")
    s_seg = sub.add_parser("seguranca", help="auditoria de segurança das fontes ou verificação de um site")
    s_seg.add_argument("acao", choices=["auditar", "verificar"])
    s_seg.add_argument("alvo", nargs="?", help="site para 'verificar' (ex.: exemplo.com)")
    sub.add_parser("varredura", help="segurança do código: gitleaks + Semgrep + Trivy -> saida/varredura_codigo_*.md")
    sub.add_parser("chave-mestra", help="gera a chave mestra do cofre AES-GCM (Linux/nuvem: ANALISE_CHAVE_MESTRA)")
    s_ct = sub.add_parser("contas", help="banco de contas: backup, listar backups, restaurar (com o app PARADO)")
    s_ct.add_argument("acao", choices=["backup", "listar", "restaurar"])
    s_ct.add_argument("pasta", nargs="?", help="pasta do backup para 'restaurar' (ex.: 2026-11-17_130500)")
    s_zf = sub.add_parser("zerar-segundo-fator", help="apaga o 2º fator de uma conta (perdeu o celular e os códigos); "
                                                       "só neste computador")
    s_zf.add_argument("email")
    s_ag = sub.add_parser("agenda", help="agenda da análise gráfica (usado pelo Agendador do Windows)")
    s_ag.add_argument("acao", choices=["executar", "listar"], help="executar = roda o que venceu; listar = mostra")
    for nome, ajuda in (("analisar", "analisa um ou mais tickers"), ("varrer", "analisa a lista do config.toml e gera um ranking"),
                        ("validar", "refaz os testes de poder preditivo com o histórico acumulado")):
        s = sub.add_parser(nome, help=ajuda)
        if nome == "analisar":
            s.add_argument("tickers", nargs="+", help="ex.: PETR4.SA VALE3.SA AAPL")
        s.add_argument("--config", default=None)
        s.add_argument("--abrir", action="store_true", help="abre o relatório no navegador")
        s.add_argument("--sem-noticias", action="store_true")
        s.add_argument("--sem-finra", action="store_true")
        s.add_argument("--debug", action="store_true")
    args = p.parse_args(argv)
    if args.cmd == "app":
        import threading
        import urllib.request

        url = f"http://127.0.0.1:{args.porta}"
        from .acesso import contas

        def endereco() -> str:
            # sem administrador ainda: o navegador abre já com o código de uso único no FRAGMENTO (#),
            # que nunca vai para o servidor nem para logs; o código fica só na pasta local (fora do git e do OneDrive).
            # Renova aqui se venceu (24 h) — mesmo com o app já rodando; None = já existe admin.
            codigo = contas.garantir_codigo_primeiro_acesso()
            return f"{url}/#primeiro-acesso={codigo}" if codigo else url

        try:  # já está no ar (ex.: clicou no atalho de novo): só abre o navegador
            with urllib.request.urlopen(f"{url}/api/saude", timeout=1.5) as r:  # nosemgrep: dynamic-urllib-use-detected
                if r.status == 200:
                    if not args.sem_abrir:
                        webbrowser.open(endereco())
                    return 0
        except OSError:
            pass
        # o app NÃO está no ar: é a hora segura de tirar os dados da pasta sincronizada (OneDrive)
        from . import ambiente
        from .acesso import banco

        mig = banco.migrar_da_pasta_antiga()
        if mig:
            print(f"banco de contas movido para {banco.CAMINHO.parent}: {mig}", flush=True)
        if ambiente.migrar_env():
            print(f".env movido para {ambiente.caminho_env()}", flush=True)
        contas.garantir_codigo_primeiro_acesso()
        if sys.stdout is None or sys.stderr is None:  # pythonw (atalho, sem janela): log em arquivo
            from .logs import abrir_log_do_servidor

            # com rotação (1 MB × 3) e fora do OneDrive: %LOCALAPPDATA%/AnaliseGrafica/logs/servidor.log
            sys.stdout = sys.stderr = abrir_log_do_servidor()

        import uvicorn

        from .api.app import criar_app

        print(f"Análise Gráfica em {url}  (API em {url}/docs) — Ctrl+C para sair", flush=True)
        if not args.sem_abrir:
            threading.Timer(1.5, lambda: webbrowser.open(endereco())).start()
        uvicorn.run(criar_app(), host="127.0.0.1", port=args.porta, log_level="warning")
        return 0
    if args.cmd == "contas":
        import urllib.request

        from .acesso import auditoria, banco, contas as ct

        if args.acao == "listar":
            for b in banco.listar_backups():
                print(f"{b['nome']}  {b['bytes'] / 1024:.0f} KB  {'com chave' if b['com_chave'] else 'SEM chave'}")
            print(f"pasta: {banco.pasta_backups()}")
            return 0
        if args.acao == "backup":
            print(ct.backup_se_preciso(0))
            return 0
        try:  # restaurar com o app no ar trocaria o banco por baixo dele
            urllib.request.urlopen("http://127.0.0.1:8765/api/saude", timeout=1.5)  # nosemgrep: dynamic-urllib-use-detected
            print("feche o app antes de restaurar (ele está no ar em 127.0.0.1:8765)")
            return 1
        except OSError:
            pass
        if not args.pasta:
            print("informe a pasta do backup (veja: python -m analisegrafica contas listar)")
            return 1
        alvo = Path(args.pasta) if Path(args.pasta).is_absolute() else banco.pasta_backups() / args.pasta
        r = banco.restaurar(alvo)
        auditoria.registrar("backup_restaurado", detalhe=f"de {alvo.name}")
        print(r, "| auditoria:", auditoria.verificar_cadeia())
        return 0
    if args.cmd == "zerar-segundo-fator":
        from .acesso import banco, contas
        with banco.conexao() as c:
            u = c.execute("SELECT id FROM usuarios WHERE email = ?", (args.email.strip(),)).fetchone()
        if u is None:
            print("conta não encontrada")
            return 1
        havia = contas.zerar_segundo_fator(u["id"], ip="linha de comando")
        print("segundo fator zerado: no próximo login a conta cadastra de novo" if havia else
              "a conta não tinha segundo fator ativo (os códigos e sessões foram limpos)")
        return 0
    if args.cmd == "chave-mestra":
        from .acesso import cofre
        print("Guarde no gerenciador de segredos e entregue ao app como ANALISE_CHAVE_MESTRA (nunca no git):")
        print(cofre.nova_chave_mestra())
        return 0
    if args.cmd == "varredura":
        from . import varredura

        r = varredura.rodar()
        print("resumo:", ", ".join(f"{s} {n}" for s, n in r["resumo"].items()), f"({r['duracao_s']} s)")
        for nome, f in r["ferramentas"].items():
            print(f"  {nome}: {'ok' if f.get('ok') else 'NÃO RODOU: ' + str(f.get('erro'))} — {len(f['achados'])} achado(s)")
        return 1 if r["resumo"]["CRÍTICA"] or r["resumo"]["ALTA"] else 0
    if args.cmd == "seguranca":
        import json
        import time as _t

        from .config import RAIZ
        from .dados import seguranca

        if args.acao == "verificar":
            if not args.alvo:
                p.error("informe o site: python -m analisegrafica seguranca verificar exemplo.com")
            r = seguranca.verificar(args.alvo, espera_ssl=60)
            print(json.dumps({"alvo": r["alvo"], "veredito": r["veredito"],
                              "ferramentas": [(i["ferramenta"], i["status"], i["resumo"]) for i in r["ferramentas"]]},
                             ensure_ascii=False, indent=1))
            return 0
        seguranca.AUDITORIA.reauditar(espera_ssl=120)  # na linha de comando dá para esperar o SSL Labs
        while seguranca.AUDITORIA.estado["status"] == "rodando":
            print(f"\rauditando fontes… {seguranca.AUDITORIA.estado['feitos']}/{seguranca.AUDITORIA.estado['total']}", end="", flush=True)
            _t.sleep(2)
        texto = seguranca.relatorio_md(seguranca.fontes())
        destino = RAIZ / "saida" / f"seguranca_{_t.strftime('%Y-%m-%d')}.md"
        destino.write_text(texto, encoding="utf-8")
        print("\n" + texto + f"\nsalvo em {destino}")
        return 0
    if args.cmd == "agenda":
        from datetime import datetime

        from . import agenda
        agenda.migrar_pasta_antiga()   # sessão 22: a agenda saiu da pasta do projeto (OneDrive)
        from .api import servicos_agenda

        if args.acao == "listar":
            for a in agenda.listar():
                print(f"[{a['id']}] {'ativo ' if a.get('ativo', True) else 'pausado'} {agenda.descrever(a)} · "
                      f"{'carteira ' + a.get('carteira_nome', '') if a.get('tipo') == 'carteira' else ', '.join(a['ativos'])} · "
                      f"{', '.join(a['periodos'])} · próxima {a['proxima_execucao']}")
            return 0
        # roda sem janela (pythonw): registra num log o que fez
        feitos = agenda.executar_pendentes(servicos_agenda._analisar_para_agenda, relatar=servicos_agenda._relatar_para_agenda)
        feitos += _alertas_com_o_app_fechado()
        if feitos:
            agenda.PASTA.mkdir(parents=True, exist_ok=True)
            with open(agenda.PASTA / "execucoes.log", "a", encoding="utf-8") as log:
                log.write(f"{datetime.now(agenda.FUSO).isoformat(timespec='seconds')} executados: {', '.join(feitos)}\n")
        return 0
    cfg = config.carregar(args.config)

    if args.cmd == "analisar":
        ok = [_analisar_um(t, cfg, args) for t in args.tickers]
        return 0 if all(ok) else 1

    if args.cmd == "validar":
        import pandas as pd

        from .analise import validacao

        print("validando (universo inteiro: alguns minutos)...", flush=True)
        texto, _ = validacao.rodar(cfg)
        destino = cfg["_raiz"] / cfg["geral"]["pasta_saida"] / f"validacao_{pd.Timestamp.today():%Y-%m-%d}.md"
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(texto, encoding="utf-8")
        print(texto)
        print(f"salvo em {destino}")
        return 0

    # varrer
    import pandas as pd

    from .relatorio.fmt import pct

    linhas = []
    for t in cfg["lista"]["tickers"]:
        R = _analisar_um(t, cfg, args)
        if not R:
            continue
        n, rg = R["niveis"], R.get("regime", {})
        linhas.append({
            "ticker": t, "preco": n["preco"], "tendencia": "alta" if n["direcao"] == 1 else "baixa", "dias": n["dias_tendencia"],
            "extensao_atr": round(n["extensao_atr"], 2), "fluxo_5d": pct(n["fluxo_5d"], 0, True), "fluxo_20d": pct(n["fluxo_20d"], 0, True),
            "sinais": n["placar"], "vpin_pct": pct(n["vpin_pct"]), "fase": rg.get("rotulo_atual", ""), "dias_fase": rg.get("dias_na_fase", ""),
            "fluxo_contra": (n["fluxo_5d"] > 0) != (n["direcao"] == 1),
        })
    if linhas:
        df = pd.DataFrame(linhas).sort_values(["sinais", "fluxo_contra", "extensao_atr"], ascending=[False, False, False])
        destino = cfg["_raiz"] / cfg["geral"]["pasta_saida"] / f"ranking_{pd.Timestamp.today():%Y-%m-%d}.csv"
        df.to_csv(destino, index=False, sep=";", encoding="utf-8-sig")
        print("\nRANKING (mais sinais de exaustão primeiro)\n" + df.to_string(index=False))
        print(f"\nsalvo em {destino}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
