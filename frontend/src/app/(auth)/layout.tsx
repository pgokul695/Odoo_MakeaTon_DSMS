import Brand from "../brand";
import ThemeSwitcher from "../theme";
export default function AuthLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <div className="min-h-dvh flex flex-col">
      <header className="flex items-center justify-between flex-wrap gap-2 px-4 sm:px-10 py-5">
        <Brand />
        <ThemeSwitcher />
      </header>
      <main className="flex flex-1 items-center justify-center px-4 pt-4 pb-16 sm:pb-24">
        <section className="auth panel w-full max-w-[460px] min-w-0">
          {children}
        </section>
      </main>
    </div>
  );
}
