/* 状態 v2 を既存エンジンの表現へ変換する。 */
(function (PO) {
  PO.adapters = PO.adapters || {};
  function adapt(raw) {
    var data = JSON.parse(JSON.stringify(raw));
    data.agents.forEach(function (agent) {
      agent.project = agent.caseId;
      (agent.tasks || []).forEach(function (task) {
        if (task.status === 'done' && task.updatedAt && Date.now() - Date.parse(task.updatedAt) <= 1800000) task.doneAt = task.updatedAt;
        (task.confirms || []).forEach(function (confirm) { confirm.id = String(confirm.approvalId); confirm.status = 'pending'; });
      });
    });
    return data;
  }
  adapt.detect = function (raw) { return raw && raw.schemaVersion === 2; };
  PO.adapters.openmausbot = adapt;
})(window.VisualOffice = window.VisualOffice || {});
