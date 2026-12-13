export default function StatCard({
    title,
    value,
    icon: Icon,
    color
}) {
    return (
        <div className="stat-card">
            <div className="stat-card-header">
                <span>{title}</span>
                <Icon size={24} color={color} />
            </div>

            <div
                className="stat-value"
                style={{ color }}
            >
                {value}
            </div>
        </div>
    );
}