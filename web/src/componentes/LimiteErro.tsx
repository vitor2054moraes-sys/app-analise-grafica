// Falha isolada também na tela (princípio 6; revisão ECC, sessão 22): um erro de JavaScript numa aba fecha SÓ aquela aba,
// com o motivo e um botão para tentar de novo — antes o React desmontava o app inteiro, inclusive a barra lateral.
import { Component, type ErrorInfo, type ReactNode } from "react";

export class LimiteErro extends Component<{ children: ReactNode }, { erro: Error | null }> {
  state: { erro: Error | null } = { erro: null };

  static getDerivedStateFromError(erro: Error) {
    return { erro };
  }

  componentDidCatch(erro: Error, info: ErrorInfo) {
    console.error("tela com erro", erro, info.componentStack);
  }

  render() {
    const e = this.state.erro;
    if (!e) return this.props.children;
    const pedaco = /dynamically imported module|Loading chunk|Failed to fetch/i.test(e.message);
    return (
      <div className="painel">
        <div className="erro" role="alert">
          {pedaco
            ? "Esta tela não carregou (o app pode ter sido atualizado enquanto estava aberto)."
            : `Esta tela encontrou um erro e foi fechada para não derrubar o resto do app: ${e.message}`}
        </div>
        <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
          <button type="button" className="botao" onClick={() => this.setState({ erro: null })}>Tentar de novo</button>
          <button type="button" className="botao fantasma" onClick={() => window.location.reload()}>Recarregar a página</button>
        </div>
      </div>
    );
  }
}
