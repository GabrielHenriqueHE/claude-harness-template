# Changelog do harness

Formato [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/); versões seguem [SemVer](https://semver.org/lang/pt-BR/).
Vale para o **harness**, não para o projeto que o usa. Antes da 1.0.0, um salto de MINOR pode quebrar o projeto.

## [Unreleased]

## [0.1.0] - 2026-11-30

### Added
- Primeira versão: skills `harness-*`, agentes `architect`/`implementer`/`test-engineer`/`reviewer`, guardrails (hooks e permissions), quality gates por stack, memória versionada e integração com Spec Kit.
- Instalador com `--update` que mantém e lista arquivos editados localmente ou que já eram do projeto; `--force` sobrescreve. Todo overwrite tem backup.
- `.harness/installed.json` (estado do projeto) e `.harness/manifest.json` (hashes originais da versão).
- `--update` recusa downgrade, avisa em salto que pode quebrar o projeto e remove arquivos que saíram do harness.
- Spec Kit opcional: `--no-speckit`/`--speckit`, com a escolha em `harness.toml` → `[speckit] enabled`.
- Bootstrap de "Use this template" remove o que é exclusivo do repo template.
- Gates com veredito `INCONCLUSIVO` (exit 3) quando nenhum gate executa.
