# servant

[English](README.md) | 日本語

servant は、1 つの Claude Code から、tmux の各 window で動く Claude Code や zsh に作業を任せる zsh plugin です。利用者は servant とだけ会話します。servant は window を作って指示を送り、終わった作業の結果を報告します。

```mermaid
flowchart TB
  user["利用者"]
  servant["servant<br>利用者と会話する Claude Code"]
  a["window 1<br>Claude Code"]
  b["window 2<br>Claude Code"]
  c["window 3<br>zsh"]

  user -->|依頼| servant
  servant -->|指示| a
  servant -->|指示| b
  servant -->|コマンド| c
  a -->|結果| servant
  b -->|結果| servant
  c -->|終了コード| servant

  classDef person fill:#4a5568,stroke:#718096,color:#e2e8f0
  classDef core fill:#3d5a6c,stroke:#5f7f92,color:#e2e8f0
  classDef out fill:#3f3f46,stroke:#63636b,color:#d4d4d8
  class user person
  class servant core
  class a,b,c out
```

servant が操作するのは、servant が作った window と、利用者が名指しで任せた window だけです。書きかけの文がある window や、作業中の window には何も入力しません。

## 必要なもの

- macOS または Linux
- zsh 5.9 以降
- tmux 3.2 以降
- Python 3.9 以降。SQLite は 3.35.0 以降が必要です。Python のパッケージは要りません。
- Claude Code。動作を確かめた版は 2.1.358 です。

servant は、Claude Code の画面と、`~/.claude` にある session と会話の記録を読みます。どちらの形式も、Claude Code の更新で変わることがあります。形式が変わると、`servant-worker` は送信を中止してエラーを返します。

## インストール

インストールの方法は 2 つあります。

| | `.zshrc` を変えない方法 | plugin manager を使う方法 |
|---|---|---|
| servant が作る window | 使える | 使える |
| 利用者が開いた zsh の window | window ごとに、先に plugin を読み込む | 使える |

### `.zshrc` を変えない方法

リポジトリを clone し、`bin/servant` を `PATH` にあるディレクトリに置きます。

```sh
git clone https://github.com/ktrysmt/servant ~/.local/share/servant
mkdir -p ~/.local/bin && ln -s ~/.local/share/servant/bin/servant ~/.local/bin/servant
```

servant が作る window では、利用者の zsh の起動ファイルが終わった後に、servant が plugin を読み込みます。起動ファイルの変更は要りません。clone の版は、`git pull` を実行するまで変わりません。

plugin を読み込んでいない zsh に、servant は何も入力しません。このような window を servant に任せるときは、先に window の中で次のコマンドを実行します。tmux-resurrect が復元した window と、`exec zsh` を実行した後の window でも同じです。

```sh
source ~/.local/share/servant/servant.plugin.zsh
```

### plugin manager を使う方法

リポジトリの変更が気付かないうちに入らないように、版を commit で固定します。先に、最新の commit を取得します。

```sh
rev=$(git ls-remote https://github.com/ktrysmt/servant refs/heads/main | cut -f1)
```

続けて同じ shell で、使っている plugin manager のコマンドを実行します。

| plugin manager | コマンド |
|---|---|
| sheldon | `sheldon add servant --github ktrysmt/servant --rev "$rev"` |
| zinit | `echo "zinit ice ver'$rev'; zinit light ktrysmt/servant" >> ~/.zshrc` |
| antidote | `echo "ktrysmt/servant pin:$rev" >> ~/.zsh_plugins.txt` |

更新するときは、コマンドが書き込んだファイルの commit を書き換えます。

インストールより前から開いている zsh では、`exec zsh` を実行して plugin を読み込みます。

## 使い方

tmux の中で `servant` を実行します。初回は、Claude Code が作業ディレクトリを信頼するかを尋ねます。

| コマンド | 動作 |
|---|---|
| `servant` | servant を起動する。起動済みなら、servant の window に移動する |
| `servant --model sonnet` | モデルを指定して servant を起動する。ほかの window の Claude Code には影響しない |
| `servant list` | servant が管理する window と状態を表示する |

servant との会話では、普段の文のほかに次の書き方を使えます。`%2` は、tmux のステータスラインに出る window の番号です。

| 入力 | 動作 |
|---|---|
| `%2 はどうなってる?` | window 2 の画面を読んで答える |
| `%2 でテストも直して` | window 2 に指示を送る。以後、servant が window 2 を管理する |
| `%2 を閉じて` | servant が管理する window 2 を閉じる |
| `/servant:new @~/src/app テストを直して` | 新しい window で Claude Code を起動し、依頼を原文のまま送る |
| `/servant:new owner/app のテストを直して` | 先にディレクトリを探す。手元にないリポジトリは clone する |
| `/servant:next %2 次は README を直して` | window 2 の作業が終わるのを待ち、`/clear` してから依頼を送る |

`/clear` の前と、Claude Code が動く window を閉じる前に、最後の回答の全文を保存します。「さっきの回答をファイルに出して」や「前の会話を開き直して」と頼めます。

servant は、作業中の window、書きかけの文がある window、送信待ちの依頼がある window を閉じません。zsh だけが動いている window を閉じると、画面の内容は残りません。

ディレクトリを書かなければ、servant は作業の場所を依頼の文から読み取ります。場所は、URL、`owner/name`、名前のどれかで書きます。servant は、以前の window のディレクトリと、`SERVANT_WORKSPACE_DIR` の 2 階層下までを探します。候補が複数あるときと、手元にないリポジトリの owner が分からないときは、利用者に尋ねます。clone には全履歴が入ります。過去のファイルの中身は、必要になったときに取得します（`--filter=blob:none`）。

## 許可の範囲

servant は、`servant-worker` というコマンドを、許可を尋ねずに実行します。`servant-worker` は window に文を入力できるので、window の Claude Code に許可した操作は、servant の指示でも実行されます。push、apply、削除、外部への投稿を指示する前に利用者へ尋ねるように、servant には指示しています。window を閉じてよいかも、window ごとに利用者へ尋ねるように指示しています。尋ねるかどうかを決めるのはモデルなので、強制力はありません。止めたい操作は、Claude Code の設定の `permissions.deny` に書いてください。

## 設定

### servant への追加の指示

`~/.config/servant/instructions.md` に書いた文を、servant は起動時に読みます。window の名前に使うディレクトリの略称や、報告の書き方を指定できます。

```markdown
- Short names of directories: `web` = my-company-website, `api` = my-company-backend
- Report in Japanese.
```

### コンテキストが埋まったときの引き継ぎ

window の Claude Code のコンテキスト使用率が 40% 以上のとき、servant は、会話の要点をファイルに書かせ、`/clear` してから次の指示を送ります。使用率は、Claude Code の status line だけが受け取ります。引き継ぎを使うには、`~/.claude/settings.json` の `statusLine` で、自分のコマンドの前に `servant-context` を置きます。sheldon でインストールした場合の例です。

```json
{
  "statusLine": {
    "type": "command",
    "command": "~/.local/share/sheldon/repos/github.com/ktrysmt/servant/bin/servant-context | ~/.claude/statusline.sh"
  }
}
```

`servant-context` は、受け取った入力をそのまま次のコマンドに渡します。`servant-context` を置かなければ、servant は引き継ぎをせずに、今の会話へ指示を送ります。tmux のステータスラインにも、使用率は出ません。

### tmux の表示

servant が管理する window には、ステータスラインの名前の前に `+` が付きます。`tmux.conf` の変更は要りません。記号は、`.zshenv` の環境変数 `SERVANT_WINDOW_MARK` で変えられます。

```sh
export SERVANT_WINDOW_MARK='*'                          # 別の文字にする
export SERVANT_WINDOW_MARK='#[fg=yellow]+#[default]'    # 色を付ける
export SERVANT_WINDOW_MARK=                             # 記号を付けない
```

変更は、新しく開いた zsh で servant を起動し直すと反映されます。

名前の後ろには、`2:+web/1773(18%)` のように、window の Claude Code のコンテキスト使用率が出ます。使用率を出すには、[コンテキストが埋まったときの引き継ぎ](#コンテキストが埋まったときの引き継ぎ)に書いた `servant-context` が必要です。servant が window を監視している間、使用率は 5 秒ごとに更新されます。会話の最初の回答が届くまでは、使用率は出ません。

記号と使用率の位置を自分で決めるには、`tmux.conf` の `window-status-format` と `window-status-current-format` に `#{@servant-mark}` と `#{@servant-context}` を書きます。`@servant-mark`、`@servant-context`、`@servant-window` のどれかを含む書式に、servant は何も足しません。記号だけを出すには、`#{@servant-mark}` だけを書きます。以前の README にあった `#{?@servant-window,+,}` を書いたままだと、`SERVANT_WINDOW_MARK` は効きません。

### tmux-resurrect

`tmux.conf` に次の 2 行を加えると、tmux を再起動した後も、servant は復元した window の管理を続けます。

```tmux
set -g @resurrect-hook-post-save-layout '~/.local/share/sheldon/repos/github.com/ktrysmt/servant/bin/servant-resurrect save'
set -g @resurrect-hook-post-restore-all '~/.local/share/sheldon/repos/github.com/ktrysmt/servant/bin/servant-resurrect restore "$(last_resurrect_file)"'
```

### 環境変数

環境変数は `.zshenv` で `export` します。

| 変数 | 既定値 | 意味 |
|---|---|---|
| `SERVANT_STATE_DIR` | `~/.local/state/servant` | 記録を置くディレクトリ。`XDG_STATE_HOME` にも従う |
| `SERVANT_WORKSPACE_DIR` | `~/workspace` | `/servant:new` がリポジトリを探し、clone するディレクトリ。空にすると既定値を使う |
| `SERVANT_TMUX_SESSION` | servant が動いている tmux セッション | 新しい window を作り、`%2` の番号を読む tmux セッション |
| `SERVANT_WINDOW_MARK` | `+` | servant が管理する window の名前の前に出す記号。空にすると出さない |
| `SERVANT_HANDOFF_PERCENT` | `40` | 引き継ぎを始めるコンテキスト使用率 |
| `SERVANT_HANDOFF_PROMPT` | 内蔵の文 | 引き継ぎのファイルを書かせる文。`{path}` がファイルのパスに変わる |
| `SERVANT_HANDOFF_DIR` | 記録のディレクトリの `handoffs` | 引き継ぎのファイルを置くディレクトリ |
| `SERVANT_CONTEXT_DIR` | 記録のディレクトリの `context` | 使用率の記録を置くディレクトリ |

## 記録する内容

servant は、送った指示、保存した回答、window の作業の目的を `~/.local/state/servant/servant.db` に残します。`/servant:next` を打つと、servant との直前の会話の写しを `~/.local/state/servant/requests` にファイルで残します。写しは自動では消えません。zsh の入力行については、文字数だけを記録します。入力した文は記録しません。servant が管理する window では、最後に実行したコマンドの先頭 500 文字を tmux の option に残します。

## 開発

```sh
python3 tests/run
ruff check .
```

試験は専用の tmux サーバーで動きます。Claude Code の代わりに `tests/fake/claude` を使うので、利用枠を消費しません。設計の理由は [docs/DESIGN.md](docs/DESIGN.md) にあります。

## ライセンス

MIT
