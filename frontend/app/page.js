// `/` The landing page: three static slides, stepped in the browser (`/?step=N`), full screen: the Shell
// draws no menu and no top bar here. Skip and Launch Demo open the Fraud Prevention App. The page calls nothing: the
// copy is the content file's (lib/const/content.js, SLIDES), so it renders with the backend down.
import { Suspense } from "react";
import Landing from "@/components/landing/Landing";

export default function HomePage() {
  return (
    <Suspense fallback={null}>
      <Landing />
    </Suspense>
  );
}
