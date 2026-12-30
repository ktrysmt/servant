# servant の設計

この文書は、servant の方針と、その理由を記録します。各部分は次のファイルにあります。

| 部分 | ファイル |
|---|---|
| zsh の hook と `servant` コマンドの定義 | `servant.plugin.zsh`、`functions/servant` |
| plugin を読み込んでいない zsh で使う `servant` コマンド | `bin/servant` |
| `bin/servant` で起動したときの、window の zsh の起動 | `zdotdir/.zshenv` |
| 専用コマンド `servant-worker` | `claude/plugin/bin/servant-worker` |
| servant への指示 | `claude/plugin/skills/start/SKILL.md` |
| 利用者が打つ `/servant:new` と `/servant:next` | `claude/plugin/skills/new`、`claude/plugin/skills/next` |
| `/servant:next` を受け取る hook | `claude/plugin/hooks/hooks.json` |
| servant だけに効く許可の規則 | `claude/settings.json` |
| コンテキストの使用率の記録 | `bin/servant-context` |
| tmux-resurrect での目印の保存と復元 | `bin/servant-resurrect` |

## 目的

利用者は servant という 1 つの Claude Code セッションと会話します。servant は、ワーカーに作業を割り当て、進み具合を見て、結果を利用者に報告します。利用者は、必要なときにワーカーの window を開いて直接操作できます。

## 用語

| 語 | 意味 |
|---|---|
| servant | 利用者が会話する Claude Code セッション |
| ワーカー | servant が管理する tmux の window。servant が作ったものと、利用者が作った後で servant に任せたものがある。中では zsh、または zsh から起動した `claude` が動く |
| 手動の window | 利用者が作り、servant に任せていない window |
| 台帳 | ワーカーの記録を持つ sqlite のファイル |

## 管理の範囲

servant が管理するのは、servant が作った window と、利用者が名指しで任せた window だけです。

- servant は手動の window に文字を送りません。改名、終了、台帳への記録、状態の監視もしません。利用者が番号で指定した window の扱いは、「番号で window を指定する」に書きます。
- 目印のない pane は、すべて利用者のものとして扱います。ワーカーを利用者が分割して増やした pane も、利用者のものです。

### 手動の window を任せる

利用者が window を名指しすると、servant は `servant-worker adopt` で目印を付け、台帳に載せます。中で動いている `claude` や zsh は止まりません。

- servant の判断では追加しません。追加を提案することもしません。管理の対象が知らないうちに増えることを防ぐためです。
- 名前は変えません。同じ名前の window が複数あるときや、window に pane が複数あるときは、利用者に pane を選んでもらいます。
- 台帳の `origin` に、servant が作った window なら `servant`、利用者が作った window なら `user` と残します。許可の範囲は、どちらのワーカーでも同じです。

### 番号で window を指定する

利用者は、普段の文に `%2` や `%6:web/recheck` と書いて window を指定します。`%` に続く数字は、tmux のステータスラインに出る window の番号です。servant は、1 つの質問や命令に 1 回の Bash で対応します。

| 利用者の文 | ワーカーの場合 | 手動の window の場合 |
|---|---|---|
| 質問 | `servant-worker read` で画面と台帳を読み、答える | `servant-worker read` で画面を読み、答える。台帳には何も書かない |
| 命令 | `servant-worker send` で送る | `servant-worker send --adopt` で window を台帳に載せて送り、載せたことを利用者に報告する |

- 番号を書いた命令は、window の名指しとして扱います。servant は、window を任せてよいかを改めて尋ねません。
- `servant-worker` は、実行の最初に番号を pane に 1 回だけ変換します。`claude` の起動を待つ間に番号がずれても、送り先は変わりません。
- 番号と名前が一致しないとき、番号に当たる window がないとき、番号が servant 自身の window を指すときは、`servant-worker` は何も入力しません。
- 手動の window に何も入力できなかったときは、`servant-worker` は window を台帳に載せません。作業中の `claude`、質問の画面、書きかけの文、copy mode などが当てはまります。servant が触れていない window を、管理の対象にしないためです。
- `servant-worker` が zsh に `claude` と入力した後で止まったときは、window を台帳に載せたままにします。載せておくと、`servant-worker watch` が `claude` の待機中への変化を報告できます。
- 台帳に載せる前に利用者が手動の window へ入力した文は、送信を止める理由にしません。利用者は、入力した後で servant に命令しているためです。

tmux と `servant-worker` では、`%2` は pane の ID です。window の番号 2 とは別の window を指すことがあるため、servant は `:2` や `:6:web/recheck` に書き換えて渡します。書き換え忘れた `%2` には、`servant-worker` が終了コード 2 を返します。pane の ID を使えるのは、1 つの window に複数の pane があるときのように、番号では pane を 1 つに絞れない場合だけです。

利用者が番号を書いてから `servant-worker` が動くまでの間に window が閉じると、番号は別の window を指します。`%6:web/recheck` のように名前も書いてあれば、`servant-worker` は不一致として止まります。

### ワーカーを利用者に返す

利用者が「自分でやる」と言うと、servant は `servant-worker release` で目印を外します。window は開いたまま残り、その後は手動の window として扱います。台帳の記録は、終了した作業として残ります。送信待ちの依頼があれば、`servant-worker release` は依頼を取り下げて内容を出力します。

### 利用者がワーカーの window を閉じる

利用者がワーカーの window を閉じると、`servant-worker` は台帳の記録を終了にします。servant は、記録を終了にしてよいかを利用者に尋ねません。window を閉じたことが、作業を終えるという利用者の意思表示だからです。

| window がなくなった原因 | 台帳の記録 | 利用者への知らせ |
|---|---|---|
| 利用者が window を閉じた。送信待ちの依頼はない | 終了にする | しない |
| 利用者が window を閉じた。送信待ちの依頼がある | 終了にし、依頼を取り下げる | 取り下げた依頼を伝える |
| tmux サーバーが終了した | 開いたまま残す | 作り直すか、記録を閉じるかを尋ねる |

- window を閉じたことは、`servant-worker watch` が 5 秒ごとの確認で検知します。`servant-worker watch` が動いていなければ、次に実行した `servant-worker list` や `servant-worker send` などが検知します。
- tmux サーバーの終了は、サーバーのプロセス ID と起動時刻で見分けます。`servant-worker` は、ワーカーの pane を最後に見たサーバーを、台帳の `server` の列に書きます。pane がなくなり、サーバーが同じなら、利用者が閉じたと判定します。
- tmux サーバーが終了したときに記録を残すのは、tmux-resurrect が window を復元するためです。
- 利用者が閉じた window を tmux-resurrect が復元すると、`servant-worker` は終了にした記録を開き直します。保存より後に閉じた window は、復元で戻るためです。取り下げた依頼は戻しません。
- 終了したワーカーの目的と「次にすること」は、`servant-worker list --all` で読めます。`servant-worker answer` と `servant-worker show` には、終了したワーカーの名前も渡せます。

### servant がワーカーの window を閉じる

利用者が閉じてよいと言ったワーカーの window を、servant は `servant-worker close` で閉じます。閉じてよいかは、利用者がワーカーごとに決めます。servant は、作業が残っていないと伝えて尋ねることはできますが、自分の判断では閉じません。

`servant-worker close` は、次のどれかに当てはまると、理由を出力して終了コード 5 を返します。window は閉じません。

| 閉じない場合 | 理由 |
|---|---|
| 送信待ちの依頼がある | 依頼が失われる |
| `claude` が作業中、質問か許可の待ち、起動中である。または背景のコマンドが動いている | 作業が途中で止まる |
| `claude` が待機中になって 5 秒たっていない | 応答と応答の間に、一瞬だけ待機中になることがある |
| zsh でコマンドが動いている。背景のコマンドと、一時停止したコマンドも含む | 作業が途中で止まる |
| 入力欄に書きかけの文がある | 利用者の文が失われる |
| 書きかけの文があるかどうかを調べられない。`servant.plugin.zsh` を読み込んでいない zsh が当てはまる | 利用者の文が失われるおそれがある |
| 会話を保存できない | 会話を復元できなくなる |
| pane が copy mode である | 利用者が画面を読んでいるおそれがある |
| tmux セッションの最後の window である | tmux セッションも終わり、接続中の端末が tmux から切り離される |

- 条件を無視して閉じるオプションは、用意していません。`/clear` を避けるオプションを servant が自分の判断で使った例が、「自動で送る依頼」にあるためです。`servant.plugin.zsh` を読み込んでいない zsh では、`servant-worker` が示す `source` のコマンドを利用者が実行するか、利用者が自分で window を閉じます。
- 閉じるときは、文字を入力せずに `tmux kill-pane` を実行します。`/exit` や `exit` を入力する方法では、入力してから終わるまでの間に状態が変わります。`claude` だけが終わって window が残ることもあります。
- 閉じる対象は、window ではなく pane の ID で指定します。window の pane が 1 つなら、window も閉じます。利用者が分割して増やした pane があれば、ワーカーの pane だけを閉じ、window は残します。根拠は `man tmux` の `kill-pane` です。
- 状態は 2 回確かめます。1 回目の後に会話を台帳へ保存し、2 回目の直後に閉じます。1 回目と 2 回目の間に会話が進んでいれば、閉じません。2 回目の確認と `tmux kill-pane` の間に利用者が打った文字は、検知できません。
- 最後の送信より後に利用者がワーカーへ直接入力していても、閉じます。閉じてよいと決めたのは利用者であり、`claude` の会話は保存するためです。
- servant 自身の window と、台帳にない window は閉じません。番号だけの指定も断ります。window を 1 つ閉じると番号がずれ、続けて閉じるときに別のワーカーを指すことがあるためです。
- zsh だけが動いているワーカーの画面は保存しません。servant は、保存しないことを利用者に伝えます。
- gitstatusd は、背景のコマンドとして数えません。Powerlevel10k などのプロンプトが、zsh の背後で動かし続けるプログラムだからです。
- 閉じた window を tmux-resurrect が復元すると、利用者が閉じた window と同じく、終了にした記録を開き直します。servant は、もう一度閉じる前に利用者へ尋ねます。

## 構成

```mermaid
flowchart TB
  user["利用者"]
  servant["servant<br>Claude Code セッション"]
  cli["専用コマンド<br>送信と台帳の更新"]
  db[("台帳<br>sqlite")]
  worker["ワーカー<br>servant が管理する window"]
  watch["監視スクリプト<br>LLM を使わない"]
  deliver["自動送信プロセス<br>LLM を使わない"]
  manual["手動の window<br>管理の対象外"]

  user -->|会話| servant
  servant --> cli
  cli --> db
  cli -->|send-keys| worker
  worker -->|状態| watch
  watch -->|変化があれば起こす| servant
  user -->|"/servant:next（hook が受け取る）"| cli
  db --> deliver
  deliver -->|send-keys| worker
  user -.->|必要なときに直接操作| worker
  user --> manual
  manual -.->|利用者が名指しで任せる| worker

  classDef person fill:#4a5568,stroke:#718096,color:#e2e8f0
  classDef core fill:#3d5a6c,stroke:#5f7f92,color:#e2e8f0
  classDef store fill:#5a5240,stroke:#7d7359,color:#e2e8f0
  classDef out fill:#3f3f46,stroke:#63636b,color:#d4d4d8
  class user person
  class servant,cli,watch,deliver,worker core
  class db store
  class manual out
```

### 使うモデル

servant の `claude` は、ワーカーや手動の window の `claude` と同じく、既定のモデルで動きます。環境変数 `ANTHROPIC_MODEL` か、設定ファイルの `model` を指定すると、指定したモデルがアカウントの既定値より優先されます。根拠は <https://code.claude.com/docs/en/model-config> です。

利用枠の上限が近いときは、利用者が `servant --model sonnet` で起動します。`servant` 関数は、`--model` の値を `claude` にそのまま渡します。`--model` は、起動した servant だけに効きます。ワーカーの `claude` は既定のモデルで動きます。

servant が既に動いているとき、`servant --model sonnet` はエラーを返し、動いている servant のモデルを変えません。モデルを変えるには、次のどちらかを使います。

- servant を `/exit` で終了し、`servant --model sonnet` で起動し直します。
- servant で `/model` を開き、Sonnet を選んで `s` を押します。`s` は、開いているセッションのモデルだけを変えます。Enter を押すか `/model sonnet` と入力すると、新しく起動するほかの `claude` の既定のモデルも変わります。

## ワーカーの置き場所

servant は、自分が動いている tmux セッションにワーカーを作ります。環境変数 `SERVANT_TMUX_SESSION` で、別のセッションを指定できます。利用者が tab を切り替えるだけで、いつでもワーカーの画面を見られるようにするためです。

- 新しい window は背後に作り、利用者が見ている window を切り替えません。
- tab の名前の前に `+` を表示し、手動の window と見分けられるようにします。`+` は表示だけのもので、window の名前には含みません。環境変数 `SERVANT_WINDOW_MARK` で、別の文字に変えることも、消すこともできます。

- tab の名前の後ろに、`2:+web/1773(18%)` のように、ワーカーの `claude` のコンテキスト使用率を表示します。使用率も表示だけのもので、window の名前には含みません。

`+` と使用率は `servant-worker` が付けるので、利用者は `tmux.conf` を変えずに済みます。

- `servant-worker` は、ワーカーの window だけに `window-status-format` と `window-status-current-format` を設定します。値は、全体の書式の window の名前の前に `#{@servant-mark}`、後ろに `#{@servant-context}` を足したものです。全体の書式と手動の window の書式は変えません。
- 記号そのものは、window の user option `@servant-mark` に入れます。tmux は user option の値を書式として展開しないので、`%` や `,` も記号に使えます。
- 使用率は、`(18%)` の形で window の user option `@servant-context` に入れます。`servant-worker` の `watch` と `list` と `show` が、`bin/servant-context` の書いたファイルを読んで更新します。`servant-worker watch` が動いていない間は、使用率は更新されません。
- `claude` が動いていないとき、使用率のファイルがないとき、会話の最初の回答がまだないときは、使用率を表示しません。1 つの window に複数のワーカーがあれば、最も大きい使用率を表示します。
- 書式は、`servant-worker` が台帳と window を突き合わせるたびに確かめます。利用者が `tmux.conf` を読み直したときや、tmux-resurrect が window を復元したときに、付け直すためです。tmux を再起動した後は、servant を起動すると `+` が戻ります。
- 全体の書式に `@servant-mark`、`@servant-context`、`@servant-window` のどれかがあれば、`servant-worker` は書式を設定しません。記号や使用率が 2 つ並ぶことを防ぐためです。利用者が window ごとに設定した書式も変えません。
- `servant-worker release` は、記号、使用率、書式を外します。

## ワーカーの識別と名前

servant はワーカーごとに `w12` のような ID を振ります。ID は、台帳と、pane の user option `@servant-id` に書きます。`@servant-id` のある pane だけがワーカーです。

window の番号は台帳に書きません。tmux の `renumber-windows` が `on` だと、window を閉じたときに番号が変わるためです。番号を送り先に使うのは、利用者が番号を書いた質問や命令に対応する 1 回の実行だけです。

window の名前は、利用者が読むために付けます。形は `<ディレクトリの略称>/<作業>` です。名前だけで作業の場所が分かるように、略称を必ず先頭に書きます。

| 作業の種類 | `<作業>` に書くもの | 例 |
|---|---|---|
| PR や Issue がある作業 | 番号だけ | `web/1773` |
| 番号のない作業 | 英小文字で 1〜2 語の話題名 | `web/cfn-guard` |

- 略称は、作業ディレクトリのパスの最後の名前に付けます。1 つのリポジトリの中で、ディレクトリごとに別の作業をすることがあるため、リポジトリの名前は使いません。
- 作業ディレクトリが git worktree の最上位なら、元の worktree のディレクトリの名前に略称を付けます。git worktree のディレクトリの名前は、作業ごとに変わるためです。
- 略称は、利用者が `~/.config/servant/instructions.md` に書いたものを使います。書かれていなければ、4 文字以下のディレクトリの名前はそのまま使います。5 文字以上なら、servant が 3〜4 文字の略称を提案します。`/servant:new` では、servant が略称を選び、作成後に報告します。
- 長さは半角 16 文字、全角 8 文字までです。超える名前を、`servant-worker` は断ります。略称が 3 文字なら、作業に 12 文字を使えます。
- 語の間は、空白ではなくハイフンでつなぎます。空白を含む名前を、`servant-worker` の `new`、`restore`、`set --name` は断ります。`/servant:next %6:<名前> <prompt>` では、空白が名前の終わりを示すためです。
- 利用者が付けた名前は、空白を含んでいても、16 文字を超えていても変えません。`/servant:next` では、空白を含む名前の window を `%6` のように番号だけで指定します。
- servant は名前と一緒に `@manual-rename` を設定します。`cd` のたびに window の名前を変える hook を利用者が使っているとき、hook が `@manual-rename` を見て改名を控えられるようにするためです。
- 利用者がワーカーの名前を変えたら、servant は台帳の名前を合わせます。
- 状態は名前に入れません。

tmux-resurrect は user option を保存しません。`bin/servant-resurrect` が `@servant-id` を保存し、復元します。目印を戻すのは、次の条件をすべて満たす pane だけです。

- 保存したときとは別の tmux サーバーにある。同じサーバーでは、window の番号がずれていることがあるためです。
- 現在のディレクトリが、保存したときと同じである。
- 同じ ID の pane がほかにない。

目印を戻さなかった window は、手動の window として扱います。

## 台帳

台帳は、状態のディレクトリの `servant.db` に置きます。状態のディレクトリは `~/.local/state/servant` です。環境変数 `XDG_STATE_HOME` か `SERVANT_STATE_DIR` で変えられます。書き込むのは専用コマンドだけです。専用コマンドを使うのは、servant、監視スクリプト、利用者が打つ `servant list` だけです。

| 記録すること | 例 |
|---|---|
| ワーカーの ID、名前、ディレクトリ | `w12`、`web/1773` |
| 目的と関連 URL | レビューの対象の PR |
| Claude Code の session ID | 再開に使う |
| servant が送った内容と時刻 | 指示文、コマンド |
| 利用者の判断 | 許可した操作とその範囲 |
| 次にすること。結果の何を確かめるかと、利用者が何を決めるかだけを書く | 利用者の回答待ち |
| 送信待ちの依頼。1 件を 1 行で `orders` の表に書く | 作業中のワーカーに次に頼む指示文 |
| `servant-worker send` と `servant-worker new --claude` に付けた `--report` の有無 | レビューなら有 |
| `/servant:next` の依頼に付ける、servant の会話の写しのパス。`orders` の表の `excerpt` の列に書く | 写しは `requests` のファイル |
| `/clear` と `servant-worker close` の前の会話。最後の回答の全文、回答した依頼、session ID、ディレクトリ、会話の記録のパスを `conversations` の表に書く | `/servant:next` の前に終わった作業の回答 |
| `servant-worker deliver` から利用者への知らせ。`notices` の表に書き、`servant-worker watch` が出力する | 書きかけの文があるため、依頼を待たせている |

作業中か待機中かという現在の状態は、台帳を根拠にせず、使うたびに tmux と Claude Code から読みます。コンテキストの使用率も台帳に書きません。使用率は `bin/servant-context` が、session ごとに状態のディレクトリの `context` のファイルへ書きます。servant を `/clear` や再起動の後に始めるときは、台帳と現在の状態を突き合わせます。

### 台帳の構造を変える

台帳の構造の版は、sqlite の `PRAGMA user_version` に番号で書きます。`servant-worker` は台帳を開くたびに番号を読み、台帳にまだない変更を `MIGRATIONS` の順に加えます。

- 構造を変えるときは、`MIGRATIONS` の最後に変更を 1 つ加えます。既にある変更は書き換えません。適用済みの台帳には、書き換えた内容が反映されないためです。
- 変更の内容は、表の追加と列の追加だけにします。加える列は、NULL を許すか、既定値を持たせます。起動中の `servant-worker watch` は、`servant-worker` を置き換えた後も古いコードで動き続け、同じ台帳に書くためです。
- 変更と番号は、1 つのトランザクションで書きます。途中で失敗すると、台帳は変更前の状態に戻ります。
- 番号を書く前に作った台帳は、版 0 として扱います。`MIGRATIONS` の最初の変更が、足りない表と `report` の列を加えます。

## 送信

送信は `tmux send-keys` で行います。`SendMessage` は起動中の Claude Code にしか届かず、zsh を操作できないためです。servant は `tmux send-keys` を直接実行せず、次の手順を踏む専用コマンドを使います。

1. `@servant-id` のある pane であることを確かめます。`@servant-id` がなく、`--adopt` もなければ中止します。
2. pane の中で動いているものが、zsh か `claude` かを確かめます。想定と違えば中止します。ただし、zsh だけが動いていて `--start` か `--resume` があれば、先に `claude` を起動します。zsh が aws-vault の中で動いていれば、profile も確かめます。手動で作った window は、認証済みの zsh のまま任されることがあるためです。
3. `claude` が作業中か、質問や許可を待っていれば中止します。質問の画面に文字を送ると、`claude` が文字を回答として扱うためです。
4. 入力欄に書きかけの文があれば中止し、利用者に知らせます。調べ方は「入力欄を調べる」に書きます。
5. 利用者が `claude` に直接入力していれば中止します。
6. 指示文を `paste-buffer -p` で貼ります。入力欄の文が指示文と一致したときだけ、指示文を台帳に書き、Enter を `send-keys` で送ります。
7. 指示文が届いたことを確かめます。`claude` では会話の記録、zsh ではカーソルの移動で判定します。

`servant-worker send` は、動いているプログラムを、pane の tty で前面にあるプロセスから判定します。`claude` のプロセスは、`~/.claude/sessions` に記録があることで見分けます。`pane_current_command` は、別のコマンドを介して起動した `claude` を見分けられません。

### 入力欄を調べる

| プログラム | 調べ方 |
|---|---|
| `claude` | 画面にある入力欄の枠を読む |
| zsh | `servant.plugin.zsh` が書いた、入力行の文字数を読む |

zsh の入力行は、画面からは見分けられません。プロンプトの形が、利用者ごとに違うためです。`servant.plugin.zsh` は、ZLE の `line-init`、`line-pre-redraw`、`line-finish` の hook で、入力行の文字数を状態のディレクトリの `zle/<zsh のプロセス ID>` に書きます。

- 書くのは文字数だけです。入力した文は、パスワードを含むことがあるので書きません。
- 文字数が変わらない間は書きません。書くときも、外部のコマンドは起動しません。
- `servant.plugin.zsh` を読み込んでいない zsh には、`servant-worker send` は何も入力しません。
- 指示文を貼った後の文字数が指示文と一致したときだけ、Enter を送ります。

### `.zshrc` を変えずに hook を読み込む

`bin/servant` で起動した servant は、新しい window の zsh に `servant.plugin.zsh` を読み込ませます。利用者が `.zshrc` を変えずに済むようにするためです。plugin の `servant` 関数で起動した servant は、この仕組みを使いません。

1. `bin/servant` は、環境変数 `SERVANT_STANDALONE` を設定して `claude` を起動します。
2. `servant-worker` は、`SERVANT_STANDALONE` があれば、`ZDOTDIR` を `zdotdir` に差し替えて window を作ります。window が本来受け取る `ZDOTDIR` は、`SERVANT_USER_ZDOTDIR` で渡します。
3. zsh は `zdotdir/.zshenv` を読みます。`zdotdir/.zshenv` は、最初に `ZDOTDIR` を本来の値に戻し、利用者の `.zshenv` を読み込みます。
4. zsh は、残りの起動ファイルを利用者のディレクトリから読みます。
5. 最初のプロンプトの直前に、`precmd` の hook が `servant.plugin.zsh` を読み込みます。`.zshrc` が読み込み済みなら、何もしません。

- `servant.plugin.zsh` を `.zshrc` より後に読むのは、`.zshrc` が `zle -N zle-line-init` のように widget を置き換えることがあるためです。
- tmux は `default-command` を `$SHELL -c` で実行します。`zdotdir/.zshenv` は、対話用でない zsh では差し替えを次の zsh に引き継ぎます。
- 次の場合は hook を読み込めません。`servant-worker` は window に何も入力せず、読み込むコマンドを示します。
  - `/etc/zshenv` が `ZDOTDIR` を設定する。
  - `.zshrc` が `precmd_functions` を丸ごと置き換える。
  - 利用者が window で `exec zsh` を実行した。
  - tmux-resurrect が window を復元した。

### 1 回の Bash で命令する

servant は、ワーカーへの命令を 1 回の Bash で終えます。Bash の呼び出しと出力は servant の会話に残り、コンテキストを使うためです。

| ワーカーの状態 | servant が実行するコマンド |
|---|---|
| `claude` が動いている | `servant-worker send --to claude` |
| zsh だけが動いている | `servant-worker send --to claude --start` |
| zsh だけが動いていて、台帳の session ID が指す会話を続ける | `servant-worker send --to claude --resume` |
| window がまだない | `servant-worker new --claude` |
| 作業中で、終わった後に続きを頼む | `servant-worker queue`。扱いは「送信待ちの依頼」に書く |

- `--start` は、zsh から `claude` を起動し、`claude` が待機中になるのを 20 秒まで待ってから指示文を送ります。`claude` が既に動いていれば、指示文だけを送ります。
- `--resume` は、台帳にある session ID の会話を、会話を始めたディレクトリで再開します。
- `--purpose`、`--next`、`--url` の内容は、指示文を送るときに台帳へ書きます。指示文を送れなければ、台帳を変えません。
- 成功したときの出力は、`6:web/recheck (w1) sent` のような 1 行です。利用者が書く `%2` と紛れないように、pane の ID は出力しません。`servant-worker watch` が動いていないときだけ、出力に `no watch is running` を加えます。servant が監視の有無を別の Bash で調べずに済むようにするためです。

### 利用者の直接入力

利用者がワーカーの `claude` に直接入力したら、servant は、利用者が入力したワーカーへの送信を止めます。servant は会話を読み直し、続きを引き受けるかを利用者に尋ねます。

Claude Code は、利用者の入力と `send-keys` の入力を同じ種類として記録します。`servant-worker send` は、最後の送信より後の入力を会話の記録から読み、台帳にある指示文と照合します。指示文と一致しない入力を、利用者の直接入力と判定します。

台帳の履歴の時刻は、ミリ秒まで書きます。`servant-worker` は、`/clear` と次の指示文を 1 秒以内に続けて送ることがあります。秒までの時刻では、`servant-worker` が送った `/clear` を、利用者の直接入力と誤って判定します。

会話の記録の形式は、Claude Code の更新で変わることがあります。形式が変わって指示文の到着を確認できなくなると、`servant-worker send` は終了コード 7 を返します。

zsh への直接入力は、`servant.plugin.zsh` の `_servant_precmd` が pane に残す最後のコマンドを、台帳と照合して判定します。`_servant_precmd` を読み込む前から開いている zsh では、直接入力を検出できません。

### 指示文の長さ

指示文は 3 行までにします。4 行以上の文を貼ると、Claude Code は文を `<pasted_content>` で囲んでワーカーに渡します。ワーカーは、囲まれた文を指示ではなく資料として扱うことがあります。長い資料はファイルに書き、servant はファイルのパスを送ります。

`/servant:new` の prompt は、行数にかかわらず全文を送ります。利用者の文を servant が書き換えないようにするためです。prompt の後に servant が足せるのは、「会話の前提を渡す」に書く追記の行だけです。

### 送信待ちの依頼

すぐに送れない依頼を、servant は台帳の `orders` の表に登録します。ワーカーが作業中のときや、先に終える依頼があるときが当てはまります。「次にすること」の欄には依頼を書きません。「次にすること」は 1 つの文を上書きする欄なので、依頼が増えるたびに、servant が文をまとめ直すことになるためです。

| 操作 | servant が実行するコマンド |
|---|---|
| 依頼を登録する | `servant-worker queue` |
| 登録した依頼を、順番を変えずに書き直す | `servant-worker queue --replace <依頼の番号>` |
| 最も先に登録した依頼を送る | `servant-worker send --queued` |
| 依頼を取り下げる | `servant-worker drop <依頼の番号>` |

- 依頼は登録した順に送ります。送った依頼と取り下げた依頼は、時刻を書いて表に残します。
- 依頼を送るのは servant です。servant を介さずに送る依頼は、「自動で送る依頼」に書きます。
- `servant-worker watch` は、依頼を受け取れる状態になったワーカーの報告に `order 12 is waiting` を付けます。依頼は送りません。終わった作業の結果によっては、待っている依頼が不要になるか、利用者の判断が必要になるためです。servant が結果を確かめてから送ります。
- `--clear` を付けて登録した依頼を送るとき、`servant-worker send --queued` は先に `/clear` を送ります。`/clear` はワーカーの会話を消すので、servant が `--clear` を付けるのは、利用者が求めたときだけです。
- `/clear` だけを 1 件の依頼として登録することはしません。`servant-worker watch` は、`/clear` の後の待機中を報告しません。このため、`/clear` の次の依頼が、送られずに残ります。
- 依頼が送信済みになるのは、`servant-worker` が依頼の文を入力して Enter を送ったときです。ワーカーの状態が理由で送れなかった依頼は、待っている状態のまま残ります。
- `servant-worker send --queued` は、文を入力する直前に、依頼がまだ待っているかを確かめます。2 つの `servant-worker send --queued` を同時に実行しても、同じ依頼を 2 回送りません。
- `servant-worker queue` の出力には、ワーカーの現在の状態が付きます。`servant-worker watch` は、登録の前から待機中のワーカーを報告しません。servant は、出力の状態が待機中なら、続けて依頼を送ります。
- 手動の window には依頼を登録できません。利用者が手動の window を名指しして後の作業を頼んだとき、servant は `servant-worker adopt` で window を台帳に載せてから登録します。

### 自動で送る依頼

次の 2 種類の依頼は、`servant-worker deliver` というプロセスが送ります。`/clear` するかどうかの判断に、モデルは関わりません。

| 依頼 | 登録するもの | 依頼の前に送るもの |
|---|---|---|
| 利用者が `/servant:next` で頼んだ新しい作業 | `/servant:next` の hook | `/clear` |
| servant が `servant-worker send` で送る作業のうち、ワーカーのコンテキスト使用率が 40% 以上のもの | `servant-worker send` | handoff のファイルを書かせる文、`/clear`、handoff のファイルを読ませる文 |

`servant-worker deliver` は 2 秒ごとにワーカーの状態を読みます。

| ワーカーの状態 | `servant-worker deliver` の動き |
|---|---|
| `claude` が待機中になって 5 秒たった | 次に送るものを 1 つ送る |
| `claude` が作業中、質問か許可の待ち、背景のコマンドの実行中 | 待つ |
| 入力欄に書きかけの文がある、copy mode である | 待つ。30 秒続けば利用者に知らせる |
| 依頼の登録より後に、利用者がワーカーへ直接入力した | 待って利用者に知らせる。利用者が了承すれば、servant が `servant-worker send --queued --after-user-input` で再開する |
| zsh だけが動いている | `/servant:next` の依頼なら、`claude` を起動して送る |

- 40% は、`bin/servant-context` が書いた `used_percentage` と比べます。しきい値は環境変数 `SERVANT_HANDOFF_PERCENT` で変えられます。使用率を読めなければ、依頼を今の会話にそのまま送ります。作業中に 40% を超えても、`servant-worker` は作業を止めません。
- `/exit` や `/compact` のように、会話そのものを操作するコマンドには handoff を挟みません。
- 40% 以上のワーカーに handoff なしで送るオプションは、用意していません。Sonnet で動かした servant が、試験でそのオプションを自分の判断で使い、`/clear` を避けたためです。今の会話で続けたいときは、利用者がワーカーの window に直接入力します。
- handoff のファイルは状態のディレクトリの `handoffs` に置き、名前に登録の時刻と依頼の番号を入れます。以前のファイルを、今回の handoff と取り違えないためです。ワーカーの `claude` がファイルを書かなければ、`/clear` せずに依頼を送り、利用者に知らせます。
- handoff のファイルを書かせる文は `servant-worker` が持っています。環境変数 `SERVANT_HANDOFF_PROMPT` で、利用者の持つスキルの呼び出しなどに変えられます。
- handoff のファイルを読ませる文と依頼は、別々に送ります。依頼が `/review` のようなコマンドのとき、ほかの文と 1 つにまとめるとコマンドとして動かないためです。
- `servant-worker deliver` は、どこまで送ったかを `orders` の `step` の列に書きます。`servant-worker deliver` が途中で止まると、`servant-worker watch` が起動し直し、続きから送ります。
- `servant-worker deliver` は、自動で送る依頼がなくなると終了します。同時に動くのは 1 つだけです。例外の内容は 状態のディレクトリの `deliver.log` に残ります。
- 報告書ができたワーカーでも、`/clear` を待ちません。回答の全文を保存し、会話も復元できるようにしているためです。

### 回答の保存と会話の復元

`servant-worker` は、ワーカーに `/clear` を送る前と、`claude` が動く window を閉じる前に、最後の回答の全文を台帳に保存します。`/clear` の後と window を閉じた後は、画面にもスクロールバックにも回答が残らないためです。回答を読み取れなければ、`/clear` を送らず、window も閉じません。

| 操作 | コマンド |
|---|---|
| 最後の回答を読む。長い回答は、先頭の 2000 文字と末尾の 800 文字を出力する | `servant-worker answer <ワーカー>` |
| 保存した回答の一覧を見る | `servant-worker answer <ワーカー> --list` |
| 保存した回答を読む | `servant-worker answer --stored <番号>` |
| 全文を出力する、ファイルに書く | `--full`、`--out <ファイル>` |
| `/clear` か `servant-worker close` で終わった会話を、新しい window で続ける | `servant-worker restore <番号> <名前>` |

- 回答は、最後の依頼より後に応答を締めくくった文をすべてつなげたものです。背景のコマンドが後から終わると、`claude` は短い応答を追加します。最後の文だけを保存すると、報告書の本文が失われます。
- 保存は会話ごとに 1 行です。後の `/clear` は、前の会話の行を書き換えません。
- 会話の記録が残っていれば、`servant-worker restore` は `claude --resume` で会話を続けます。Claude Code は、記録を既定で 30 日後に消します。
- 会話の記録がなければ、`servant-worker restore` は新しい `claude` を起動し、保存した依頼と回答を読ませます。途中のやり取りは戻りません。
- 会話の記録に回答が見つからないとき、`servant-worker` は使用率のファイルのトークン数も調べます。0 なら、まだ何も話していない会話として扱います。0 でなければ、記録の形式が変わったおそれがあるので `/clear` を送りません。使用率のファイルがなければ、会話の記録に `message` を持つ行が 1 つもないことで、まだ何も話していないと判定します。

## `/servant:next`

`/servant:next %2 <prompt>` は、window の番号で指定したワーカーに、新しい作業を空の会話で始めさせます。普段の文で頼んだ作業は、今の会話の続きとして扱います。

- `hooks.json` の `UserPromptExpansion` hook が、`servant-worker next` を実行します。`servant-worker next` は依頼を登録し、`servant-worker deliver` を起動します。結果は hook の表示として利用者に見えます。servant のモデルは動きません。
- `servant-worker watch` が動いていないときだけ、`servant-worker next` はコマンドを servant に渡します。servant が `servant-worker watch` を起動しないと、終わった作業を利用者に知らせられないためです。
- 目的には prompt の先頭の 60 文字を書きます。servant は、結果を報告するときに目的を書き直します。
- 手動の window を指定すると、`servant-worker next` は window を台帳に載せてから依頼を登録します。番号を書いた命令を、window の名指しとして扱うためです。`claude` も zsh も動いていない手動の window は断ります。
- `/servant:next` は手で打ち、prompt だけを貼り付けます。コマンドごと貼り付けた文を、Claude Code は普通の文として servant に渡します。このとき servant は、`servant-worker queue --clear` で依頼を登録します。
- `UserPromptSubmit` hook は使いません。`UserPromptSubmit` hook は、ほかのセッションから届いたメッセージでも動くためです。ワーカーの文が、利用者の命令として扱われるおそれがあります。

### 会話の写しを渡す

`/servant:next` の prompt も、servant の会話を前提にすることがあります。`servant-worker next` は、依頼を登録するときに、直前の会話をファイルに書き写し、パスを依頼に付けます。servant のモデルは動きません。

| 項目 | `/servant:new` | `/servant:next` |
|---|---|---|
| ファイルを書くもの | servant のモデル | `servant-worker next` |
| ファイルの内容 | prompt に必要な内容。事実と未検証の見立てを分ける | 直前の会話の写し。事実と見立ては分かれていない |
| ファイルを渡す条件 | prompt が会話を前提にしている | servant の会話がある。前提にしているかどうかは、ワーカーが判断する |

- 写しは、servant が最後に答えた利用者の文から始まり、依頼の直前で終わります。`/` で始まる文からは始めません。利用者が、servant の 1 つの質問に、複数の `/servant:next` で答えることがあるためです。
- 写しは 20000 文字までです。超えた分は古い方から省き、省いた文字数を書きます。写しより前の会話は、写しの末尾に書いた会話の記録のパスから探せます。
- 写しの先頭には、依頼と関係がない場合があること、servant の発言は誤りや推測を含むこと、servant の発言は利用者の決定でも許可でもないことを書きます。
- `/` で始まる依頼では、追記の行を先に送り、ワーカーが写しを読み終えてから依頼を送ります。追記の行がコマンドの引数になることを防ぐためです。
- 写しを作れなければ、依頼だけを送り、hook の表示で利用者に知らせます。
- Claude Code は、会話の記録を遅れて書くことがあります。`servant-worker next` は、servant の応答が記録にそろうまで、2 秒を上限に待ちます。根拠は <https://code.claude.com/docs/en/hooks> です。
- 写しは、利用者だけが読める権限で `requests` に置きます。`servant-worker` は写しを消しません。

## `/servant:new`

`/servant:new [@<dir>] <prompt>` は、ワーカーの作成、`claude` の起動、prompt の送信をまとめて行います。利用者は、名前や目的を文章で説明せずに済みます。

| 決めること | 決め方 |
|---|---|
| prompt | 利用者が打った文字列をそのまま使う |
| ディレクトリ | 利用者が打ったパスを使う。パスがなければ「ディレクトリを決める」の手順で決め、作成後に利用者へ報告する |
| 名前、目的、次にすること | servant が prompt から決め、作成後に利用者へ報告する |
| prompt が前提にしている会話の内容 | servant がファイルに書いてワーカーに渡し、作成後に利用者へ報告する |

- servant は `servant-worker new --claude` を 1 回だけ実行します。`servant-worker new --claude` は、`claude` が待機中になるのを 20 秒まで待ってから prompt を送ります。
- `claude` の起動が確認画面で止まると、`servant-worker new --claude` は prompt を送らずに終了コード 5 を返します。window は残ります。利用者が確認画面に答えた後、servant が `servant-worker send` で prompt を送ります。

### ディレクトリを決める

作業の場所を prompt から読み取るのは servant のモデルです。場所をディレクトリに変えるのは `servant-worker locate` です。探し方をコマンドに固定したのは、同じ場所からいつも同じディレクトリを得るためです。

1. `servant-worker locate` が、手元のディレクトリを探します。
2. 見つからず、利用者が URL か `owner/name` を書いていれば、`servant-worker clone` が `SERVANT_WORKSPACE_DIR` に clone します。
3. servant が、決まったディレクトリにワーカーを作ります。

| 利用者が書いたもの | `servant-worker locate` の照合 |
|---|---|
| パス | あるかどうかだけを調べる。`SERVANT_WORKSPACE_DIR` からの相対パスも使える |
| URL、`owner/name` | リポジトリの remote の URL と照合する。`origin` が一致するものを優先する |
| 名前 | ディレクトリの名前と照合する。一致するものがなければ、`origin` のリポジトリの名前と照合する |

- 探す範囲は、台帳にあるワーカーのディレクトリと、`SERVANT_WORKSPACE_DIR` の 2 階層下までです。台帳を使うのは、`SERVANT_WORKSPACE_DIR` の外のリポジトリと、リポジトリの中のディレクトリも名前で見つけるためです。
- 同じリポジトリの clone と git worktree があれば、clone を選びます。git worktree は、ほかの作業のために作られたものだからです。bare リポジトリを選ぶのは、clone がないときだけです。
- 候補が複数残ると、`servant-worker locate` は一覧を出力して終了コード 4 を返します。servant は利用者に尋ねます。
- submodule は候補にしません。親のリポジトリが commit を固定しているためです。
- owner が分からないリポジトリは clone しません。同じ名前の別のリポジトリを実行する危険があるためです。
- 手元にある clone は更新しません。ブランチの切り替えと更新は、ワーカーの作業です。

`servant-worker clone` は `git clone --filter=blob:none` を使います。`--depth 1` の clone で `gh pr checkout` を実行すると、git は履歴の大半を取得し、しかも merge-base は得られません。cli/cli（14078 commits）で測った結果は次のとおりです。

| 方法 | clone | `gh pr checkout` | checkout 後の `.git` | merge-base |
|---|---|---|---|---|
| `--depth 1` | 4 秒 | 11〜12 秒 | 57〜63 MB | なし |
| `--filter=blob:none` | 8 秒 | 2〜4 秒 | 30〜32 MB | あり |

- clone は一時的な名前で作り、完成してから名前を変えます。途中で止まった clone を、後で見つけて使わないようにするためです。
- 同じ名前のディレクトリがあれば、上書きせずに終了します。
- URL に含まれるパスワードは、git に渡さず、出力もしません。
- clone した直後の `claude` は、フォルダを信頼するかを尋ねます。親のディレクトリへの信頼は、中にある git リポジトリには及びません。根拠は <https://code.claude.com/docs/en/permissions> です。

### git worktree を使うかどうか

git worktree を使うかどうかは、ワーカーの `claude` が決めます。リポジトリの CLAUDE.md やスキルが git worktree の作り方を指定することがあり、servant はそれらを読まないためです。servant も作ると、git worktree が二重になります。

例外は、別のワーカーが同じ作業ツリーを使っていて、prompt がファイルの変更を求める場合です。servant は `origin/HEAD` から git worktree を作り、その中でワーカーを始めます。作ってよいかは尋ねず、作成後に報告します。`origin/HEAD` にない変更の続きを頼まれたときは、利用者に尋ねます。

### 会話の前提を渡す

ワーカーに届くのは、servant が送った文だけです。servant の会話は届きません。「1. ok」や「では立案して」のような prompt は、servant の質問や調査の結果を知らないと理解できません。このような prompt を送るとき、servant は必要な内容をファイルに書き、パスもワーカーに渡します。

| prompt | ワーカーに送る文 |
|---|---|
| 単独で理解できる | prompt だけ |
| servant の会話を前提にする | prompt、空行、追記の行を、この順につなげた 1 つの文 |
| servant の会話を前提にし、`/` で始まる | 追記の行を先に送る。prompt は送信待ちの依頼として登録し、ワーカーがファイルを読み終えてから送る |
| 前提の内容が、servant の会話にも残っていない | prompt だけ。ワーカーが何を知らないかを利用者に報告する |

- prompt は一字も変えません。追記の行は `[Added by the servant` で始めます。ワーカーと、window を見る利用者が、利用者の文と servant の文を見分けられるようにするためです。
- `/` で始まる prompt には、追記の行をつなげません。つなげると、追記の行がコマンドの引数になるためです。
- ファイルは状態のディレクトリの `requests` に置きます。内容は、prompt が指す質問や提案の原文、確かめた事実とその根拠、servant の未検証の見立ての 3 つに分けます。ワーカーが、servant の推測を確認済みの事実として扱わないようにするためです。
- ファイルには、ワーカーへの指示を書きません。何をするかを決めるのは、利用者の prompt だけです。利用者が言っていない許可や決定も書きません。
- servant は、ファイルを書くために新しく調べることはしません。
- ファイルを渡してよいかは、利用者に尋ねません。渡した内容とパスを、作成後の報告に書きます。

### 読み込む範囲

`/servant:new` を使えるのは servant だけです。`servant` 関数が `claude/plugin` を `--plugin-dir` で渡し、`claude/settings.json` を `--settings` で渡します。どちらも起動した servant だけに効くので、ほかのセッションに `/servant:new` は現れません。

`claude/plugin/bin` は、servant の Bash の `PATH` に加わります。根拠は <https://code.claude.com/docs/en/plugins-reference> です。servant が `servant-worker` を名前だけで呼べるので、許可の規則は plugin の置き場所によらず `Bash(servant-worker *)` で済みます。

`/servant:<名前>` の形のコマンドを増やすときは、`claude/plugin/skills/<名前>/SKILL.md` を加えます。

## 監視

`servant-worker watch` は 5 秒ごとにワーカーの状態を読みます。servant は `servant-worker watch` を背景の Bash として起動します。対応の要る変化があると `servant-worker watch` が終了し、Claude Code が servant を起こします。変化がない間は、利用枠を消費しません。

`servant-worker watch` は、同じ変化を 2 回続けて読んだときだけ報告します。`claude` が、応答と応答の間に一瞬だけ待機中になることがあるためです。利用者が直接操作しているワーカーの変化は、送信待ちの依頼があっても報告しません。待っている依頼は、`servant-worker list` の出力で分かります。

| 変化 | servant の動き |
|---|---|
| 利用者の読む報告書ができた | `servant-worker answer` で回答を 1 回読み、5 行以内の要約と window の番号と名前を利用者に伝える |
| 報告書以外の指示を受けた `claude` が待機中になった | 結果を読み、報告する |
| 送信待ちの依頼があるワーカーの作業が終わった | 結果を読み、依頼が結果に合っていれば送る。合わなければ利用者に尋ねる |
| 自動で送る依頼のために `/clear` した | 保存した回答を読み、終わった作業の結果と、次の作業が始まったことを報告する |
| 自動で送る依頼が、30 秒を超えて待たされている | 理由と window を利用者に伝える |
| `claude` が質問や許可を待っている | 待っている内容を利用者に伝える |
| zsh のコマンドが終わった | 終了コードと画面を読み、報告する |
| `claude` が、servant の指示なしに終了した | 利用者に伝え、再開するかを尋ねる |
| `claude` が 15 分続けて作業中である | 画面を読み、止まっていないかを判断する |
| `claude` の起動が 20 秒たっても終わらない | 画面を読み、確認画面が出ていれば利用者に伝える |
| 利用者がワーカーの window を閉じ、送信待ちの依頼が取り下げられた | 取り下げた依頼を利用者に伝える |
| tmux サーバーが再起動し、ワーカーの window が戻っていない | 作り直すか、記録を閉じるかを尋ねる |

zsh は、終わったコマンド、開始時刻、終了コードを、`precmd` で pane の user option `@servant-last` に書きます。書くのは、`@servant-id` のある pane だけです。

### 利用者が読む報告書

人が全文を読む結果について、servant は 5 行以内の要約と、全文のある場所を伝えます。レビュー、分析、報告書などが当てはまります。利用者には、window を開いて読む時間がないことが多いためです。

要約の材料は、`servant-worker answer` の 1 回の出力だけです。長い報告書は、結論が先頭にあります。`servant-worker read` が出す画面の最後の 40 行には、結論が入りません。servant は、報告書のファイルを開くことも、内容を調べ直すこともしません。servant のコンテキストを節約するためです。

- servant は、命令を送るときに `--report` を付けるかどうかを決めます。`servant-worker` は、`--report` の有無を台帳に書きます。
- 台帳の「目的」の文からは、報告書かどうかを判定しません。同じワーカーでも、命令ごとに結果の種類が変わるためです。
- 報告書ができると、`servant-worker` の `watch`、`list`、`read` の出力に `the result is a report for the user` が付きます。
- 報告書ができたワーカーに `servant-worker read` を実行しても、画面は出ません。`servant-worker read` は、代わりに `servant-worker answer` を案内します。
- 報告書ができたワーカーに、servant が送る依頼が待っていても、servant は依頼を送りません。次の依頼を送ると、報告書が画面から流れるためです。利用者が読み終えたと伝えた後に送ります。自動で送る依頼は、回答を保存するので待ちません。

### 画面を読む量

`servant-worker read` が出すのは、画面の最後の 40 行、4000 文字までです。`--lines` で行数を変えると、文字数の上限は 1 行あたり 100 文字で変わります。`claude/settings.json` は、上限のない `tmux capture-pane` を禁止します。

## aws-vault の認証

TOTP は利用者だけが入力します。servant とワーカーは TOTP を生成しません。

- servant は、AWS を使う指示を送る前に `aws-vault list` で session の残り時間を調べます。
- 入力が要る見込みなら、ワーカーの名前、profile、目的を利用者に伝えてから送ります。
- 認証をやり直すときは、`claude` の session ID を台帳に書き、`/exit` を送り、利用者に案内してから、aws-vault を介して `claude --resume <session ID>` を実行します。

## 許可の範囲

ワーカーは、servant が送った文と利用者が入力した文を区別できません。servant の誤解が利用者の承認として扱われないように、送ってよい内容を分けます。

| 操作 | 利用者の許可 |
|---|---|
| ワーカーの作成と命名 | 不要 |
| 利用者が URL か `owner/name` を書いたリポジトリの clone、`/servant:new` での git worktree の作成 | 不要 |
| 調査とレビューの指示、続行の指示 | 不要 |
| 待機中の `claude` の終了と再開 | 不要 |
| 作業中のプログラムの停止 | 必要 |
| ワーカーの window を閉じる | ワーカーごとに必要 |
| push、apply、削除、外部への投稿 | 操作ごとに必要 |

`/servant:new` と `/servant:next` の prompt は利用者自身の文なので、許可を改めて尋ねずに送ります。

送信待ちの依頼に利用者の許可が必要なとき、servant は登録する前に許可を取ります。servant の会話を `/clear` で消すと、許可の記録が会話から失われるためです。登録した依頼は、許可を改めて尋ねずに送ります。

ワーカーの出力には、PR のコメントのように他人が書いた文が混ざります。servant は、出力に書かれた依頼を利用者の指示として扱いません。

ファイルを変更する作業には、ワーカーごとに git worktree を割り当てます。同じディレクトリを複数のワーカーで共有すると、1 つのワーカーがブランチを切り替えたときに、ほかのワーカーのファイルも変わるためです。
- servant の質問に `/servant:next` で「1. ok」と答えると、`/clear` した後のワーカーは写しを読み、質問の内容に沿って答えます。単独で理解できる依頼にも、ワーカーは依頼どおりに答えます。
- `/servant:next` で送った `/greet さっきの合言葉` は、ワーカーが写しを読み終えた後に、コマンドとして動きます。
- 4 つの `/servant:next` を同時に登録しても、写しは依頼ごとに 1 つずつできます。写しを作れないときも、依頼は登録されます。
- `/servant:new` にディレクトリを書かないと、servant は名前、略称、PR の URL から場所を読み取ります。手元にないリポジトリは clone します。場所が書かれていないときと、同じ名前のリポジトリが 2 つあるときは、ワーカーを作らずに尋ねます。同じディレクトリを使うワーカーがあれば、git worktree を作ります。ワーカーの `claude` には `tests/fake/claude` を使いました。

## まだ確かめていないこと

- 会話の記録が実際に遅れて書かれたときの、`/servant:next` の写しの内容
- 本物の aws-vault の中の zsh への送信。profile の照合は、同じプロセス構成の代用プログラムで確かめました。
- TOTP のダイアログが出ている間の、ワーカーの状態の見え方
- aws-vault を介して起動した `claude` の、pane ID による判定
- `-d 12h` で作った aws-vault の session を、`-d` のない alias が使い回すかどうか
- 実際に 40% を超えた会話での handoff と `/clear`。試験は Haiku と低いしきい値で行いました。
- aws-vault の中の zsh だけが動いているワーカーへの `/servant:next`
- push のように許可が必要な依頼を登録する前に、servant が許可を取るかどうか
- window を閉じる前に、servant が利用者の許可を取るかどうか
- `/servant:new` で clone した直後に、本物の Claude Code がフォルダの信頼を尋ねるときの動き
- 本物の Claude Code が動く window を `servant-worker close` で閉じたときの、`SessionEnd` hook の動き。試験は `tests/fake/claude` で行いました。

## 決まっていないこと

- Jira のチケットとワーカーを結び付ける方法。台帳には URL の欄だけを用意しました。
