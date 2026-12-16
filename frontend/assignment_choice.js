function chooseExistingAssignments(assignments) {
  return new Promise(resolve => {
    const dialog = document.createElement('dialog');
    dialog.className = 'swimmer-editor';
    dialog.setAttribute('aria-labelledby', 'assignment-choice-title');
    const title = document.createElement('h2');
    title.id = 'assignment-choice-title';
    title.textContent = 'Existing instructor assignments';
    const help = document.createElement('p');
    help.textContent = 'Keep these instructors or let matching reassign these groups? Keeping assignments still requires complete profiles, qualifications and available capacity. Swimmer groups stay together.';
    const list = document.createElement('ul');
    assignments.forEach(item => {
      const row = document.createElement('li');
      row.textContent = `Class ${item.class_id}: ${item.instructors.map(([id, name]) => name ? `${name} (${id})` : id).join(', ')}`;
      list.append(row);
    });
    const finish = value => { dialog.close(); dialog.remove(); resolve(value); };
    dialog.append(title, help, list);
    for (const [label, value] of [['Keep existing instructors', 'keep'], ['Reassign instructors', 'reassign'], ['Cancel', null]]) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'button button-secondary';
      button.textContent = label;
      button.addEventListener('click', () => finish(value));
      dialog.append(button);
    }
    dialog.addEventListener('cancel', event => { event.preventDefault(); finish(null); });
    document.body.append(dialog);
    dialog.showModal();
  });
}
