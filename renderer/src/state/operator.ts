/** The original app's attribution name. Not a sign-in. */
let operatorName = "";
export const readOperator = () => operatorName;
export const saveOperator = (name: string) => { operatorName = name.trim(); };
export function operator() {
  const name = readOperator();
  return name ? { operator: name } : {};
}
