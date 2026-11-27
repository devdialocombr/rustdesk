# Arquivos da marca

Este diretório inclui os assets de **Diálo Suporte**, derivados do símbolo e da assinatura visual do [site oficial da Diálo](https://dialo.com.br/). A versão vetorial adapta o favicon para renderização no Flutter. Os PNGs, o ICO e o ICNS usam o desenho de origem.

Salve os sete arquivos abaixo em `branding/` e faça commit no fork. Os nomes diferenciam maiúsculas de minúsculas nos runners Linux. Use as mesmas cores e o mesmo símbolo em todos os formatos.

| Arquivo | Especificação | Onde aparece |
| --- | --- | --- |
| `icon.png` | PNG RGBA, 1024 × 1024 px. Use um símbolo quadrado centrado, fundo transparente e margens suficientes para leitura em 32 px. | Ícones PNG do Linux, prévias e ícones Android legados. O script gera as versões de 32, 64, 128, 256 e 512 px. |
| `logo.svg` | SVG com `xmlns="http://www.w3.org/2000/svg"` e `viewBox="0 0 256 256"`. Use formas vetoriais autocontidas. Converta texto em curvas. | Interface Flutter, ícone vetorial instalado no Linux e logotipo em `res/`. |
| `windows.ico` | ICO multirresolução com transparência, contendo quadros de 16, 32, 48, 64 e 256 px quadrados. | Instalador EXE, executável Windows e bandeja. |
| `macos.icns` | ICNS com as representações de 16, 32, 128, 256 e 512 px em 1× e 2×. Inclua obrigatoriamente 512 px @2× (1024 × 1024 px). | Ícone do bundle Flutter para macOS. |
| `windows-splash.png` | PNG RGBA, 96 × 32 px. Use marca horizontal ou símbolo centralizado. | Tela de extração do instalador EXE. |
| `android-foreground.png` | PNG RGBA, 432 × 432 px. Mantenha os elementos essenciais na região central de 264 × 264 px e deixe o restante transparente para o recorte do launcher. | Camadas frontal e monocromática do ícone adaptativo, sobre fundo branco. |
| `android-notification.png` | PNG RGBA, 96 × 96 px. Silhueta branca sobre transparência, com bordas suavizadas no canal alfa. | Ícone de notificação Android e máscara da bandeja macOS. |

O script escreve os ícones adaptativos em `flutter/android/app/src/main/res/mipmap-*`. Cada linha abaixo indica a dimensão quadrada em pixels do arquivo gerado.

| Densidade | `ic_launcher.png` e `ic_launcher_round.png` | `ic_launcher_foreground.png` | `ic_stat_logo.png` |
| --- | ---: | ---: | ---: |
| mdpi | 48 | 108 | 24 |
| hdpi | 72 | 162 | 36 |
| xhdpi | 96 | 216 | 48 |
| xxhdpi | 144 | 324 | 72 |
| xxxhdpi | 192 | 432 | 96 |

Para montar o ICNS no macOS, prepare um diretório `AppIcon.iconset` com os PNGs correspondentes. Por exemplo, `icon_512x512.png` tem 512 × 512 px e `icon_512x512@2x.png` tem 1024 × 1024 px. Execute `iconutil -c icns AppIcon.iconset -o branding/macos.icns`.
