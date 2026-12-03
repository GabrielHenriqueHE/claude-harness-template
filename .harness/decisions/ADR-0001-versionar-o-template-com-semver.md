# ADR-0001: Versionar o template com SemVer

- **Status**: Aceito <!-- pelo L0 em 2026-11-30: "Vamos seguir com 0.1.0" / "Alternativa local" -->
- **Data**: 2026-11-30
- **Decisores**: Gabriel

## Contexto
Projetos derivados recebem arquivos do harness por cópia e por `--update`. Sem versão confiável não dá para saber o que cada projeto usa nem se atualizar quebra algo. O L0 pediu um padrão que sempre versione o repo de template.

## Decisão
- `.harness/VERSION` é a fonte única (`MAJOR.MINOR.PATCH`); `extension.yml` acompanha. Indica a versão do harness, não a do projeto.
- Contrato versionado: tudo o que é distribuído (`HARNESS_OWNED`, `PROJECT_OWNED` e `settings.json` em `install.py`), a CLI dos scripts e o formato do `harness.toml`.
- MAJOR: quebra um projeto no `--update` (remover/renomear skill, agente ou hook; mudar formato do `harness.toml`, CLI ou exit codes; endurecer threshold ou guard; subir o Python mínimo). MINOR: adição compatível. PATCH: correção ou texto.
- Antes da 1.0.0: quebra → MINOR (marcar **BREAKING** no CHANGELOG); correção → PATCH.
- Primeira versão: 0.1.0.
- Release local: `.harness/release.py bump` + CHANGELOG + tag anotada `vX.Y.Z`. A CI valida e publica o release a partir da tag.
- A CI reprova mudança distribuída sem aumento de versão.

## Alternativas consideradas
| Alternativa | Por que não |
|---|---|
| Começar em 1.0.0 | O L0 optou por 0.1.0 |
| `release-please` | Automatiza mais, mas adiciona dependência externa; o L0 escolheu a alternativa local |

## Consequências
- Positivas: `--update` recusa downgrade e avisa em salto que pode quebrar.
- Negativas / custos aceitos: o nível do bump (major/minor/patch) é julgamento humano; a CI só garante que houve bump.
- Como verificar: `python3 .harness/release.py check` e `.harness/tests/test_release.py`.
