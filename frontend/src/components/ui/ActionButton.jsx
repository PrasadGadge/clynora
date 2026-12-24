export default function ActionButton({ variant = "primary", className = "", children, ...props }) {
  return (
    <button className={`cb-button cb-button--${variant} ${className}`.trim()} {...props}>
      {children}
    </button>
  );
}
