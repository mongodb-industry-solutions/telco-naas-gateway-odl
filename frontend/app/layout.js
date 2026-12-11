import "./globals.css";
import { Providers } from "./providers";
import Shell from "@/components/shell/Shell";
import { backendOrNull } from "@/lib/backend";
import { NAME } from "@/lib/const/content";

export const metadata = {
  title: NAME,
  description: "MongoDB Industry Solutions: a telco Agent Gateway on a MongoDB operational data layer (synthetic data).",
};

export default async function RootLayout({ children }) {
  const nav = await backendOrNull("/api/nav");
  return (
    <html lang="en">
      <body>
        <Providers>
          <Shell nav={nav}>{children}</Shell>
        </Providers>
      </body>
    </html>
  );
}
