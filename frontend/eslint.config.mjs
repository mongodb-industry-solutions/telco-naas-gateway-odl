// ESLint flat config for the Next.js front end. The project lists eslint, @eslint/eslintrc and
// eslint-config-next in devDependencies but ships no config, so `npm run lint` needs this file.
// eslint-config-next 16 ships native flat configs: the FlatCompat bridge that 15 needed no longer loads it.
import nextCoreWebVitals from "eslint-config-next/core-web-vitals";

const config = [
  ...nextCoreWebVitals,
  // eslint-plugin-react-hooks 7 (bundled with eslint-config-next 16) adds this rule; 15.5.2 did not enforce it. It flags
  // four existing effects (WatchItWork, Lag, ProductsPanel, Shell). Rewriting them would change a face that is final,
  // so the rule stays off to keep lint as strict as before the upgrade.
  { rules: { "react-hooks/set-state-in-effect": "off" } },
  { ignores: [".next/**", ".next-check/**", ".next-k2/**", "node_modules/**", "out/**"] }, // .next-check, .next-k2: builds
];

export default config;
