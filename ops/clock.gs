/**
 * 雙報的鬧鐘（Google Apps Script，免費，跑在你自己的 Google 帳號）
 * 作用：準時叫 GitHub 更新晚報；晨報或晚報沒出來時寄信給你。不依賴 Claude 的額度，也碰不到 LINE 金鑰。
 *
 * 安裝（約 10 分鐘）
 * 1. GitHub → Settings → Developer settings → Fine-grained tokens → 新增：
 *    只選 leppjoe1020/Stocks，權限只開 Actions：Read and write，期限 1 年。
 * 2. script.google.com 新增專案，貼上這個檔案。
 * 3. 專案設定 → 指令碼屬性 → 新增 GH_TOKEN，值貼上第 1 步的金鑰（不要貼在程式裡）。
 * 4. 專案設定把時區設為 Asia/Taipei，執行一次 install()，按允許。
 * 金鑰到期前 Google 會照常執行但 GitHub 會拒絕，這時你會收到「觸發失敗」的信。
 */
const REPO = 'leppjoe1020/Stocks';
const RAW = 'https://raw.githubusercontent.com/' + REPO + '/main/';

function install() {
  ScriptApp.getProjectTriggers().forEach(t => ScriptApp.deleteTrigger(t));
  const daily = (fn, h, m) => ScriptApp.newTrigger(fn).timeBased().everyDays(1).atHour(h).nearMinute(m).inTimezone('Asia/Taipei').create();
  daily('evening', 20, 5);        // 主要觸發（Google 允許前後 15 分鐘誤差）
  daily('eveningBackup', 20, 45); // 還沒更新才再叫一次
  daily('eveningWatch', 22, 10);  // 還是沒有就再叫最後一次，並寄信
  daily('morningWatch', 6, 45);   // 晨報沒出來就說一聲
}

const day = () => Utilities.formatDate(new Date(), 'Asia/Taipei', 'yyyy-MM-dd');
const weekday = () => { const d = Number(Utilities.formatDate(new Date(), 'Asia/Taipei', 'u')); return d <= 5; };
const json = f => JSON.parse(UrlFetchApp.fetch(RAW + f + '?t=' + Date.now()).getContentText());
const mail = (title, body) => MailApp.sendEmail(Session.getEffectiveUser().getEmail(), title, body);

function dispatch(workflow, inputs) {
  const r = UrlFetchApp.fetch('https://api.github.com/repos/' + REPO + '/actions/workflows/' + workflow + '/dispatches', {
    method: 'post', contentType: 'application/json', muteHttpExceptions: true,
    headers: { Authorization: 'Bearer ' + PropertiesService.getScriptProperties().getProperty('GH_TOKEN'), Accept: 'application/vnd.github+json' },
    payload: JSON.stringify({ ref: 'main', inputs: inputs || {} })
  });
  if (r.getResponseCode() !== 204) mail('觸發失敗：' + workflow, '狀態 ' + r.getResponseCode() + '\n' + r.getContentText().slice(0, 500));
}

function evening() { if (weekday()) dispatch('daily-update.yml'); }
function eveningBackup() { if (weekday() && json('data.json').asOf !== day()) dispatch('daily-update.yml'); }

function eveningWatch() {
  if (!weekday()) return;
  const d = json('data.json').asOf, i = json('insights.json').date;
  if (d !== day()) dispatch('daily-update.yml');   // 最後一次；還是抓不到，LINE 會說「今晚沒有更新」
  if (d !== day()) mail('今晚沒有收盤資料', '資料日還是 ' + d + '。今天如果休市可以忽略。');
  else if (i !== d) mail('今晚沒有新聞與評語', '收盤資料有更新，但評語還停在 ' + i + '，通常是 Claude 額度用完。');
}

function morningWatch() {
  if (json('morning.json').date === day()) return;
  dispatch('morning-push.yml', { mode: 'none' });   // LINE 說「今天沒有晨報」
  mail('今天沒有晨報', '06:45 還沒有看到今天的 morning.json。');
}
