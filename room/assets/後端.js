/* 房間跟後端唯一的接點：window.DD_CALL(動作, 資料) → 結果物件。
   建房間的 Muse 只改這個檔：把下面換成這個平台呼叫後端 action 的寫法。其他畫面檔案都不要改。
   動作名稱、欄位、要做什麼：backend/後端規格.md。失敗時丟 Error，或回 {error:'用戶看得懂的原因'}。 */
window.DD_CALL = window.DD_CALL || undefined;
