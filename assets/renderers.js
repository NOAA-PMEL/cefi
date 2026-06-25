// assets/renderers.js

// 1. Explicitly initialize namespaces safely to avoid crashes
window.dashAgGridComponentFunctions = window.dashAgGridComponentFunctions || {};

// Shortcut assignments for local readability
var dagcomponentfuncs = window.dashAgGridComponentFunctions;


// 2. Your Button Cell Renderer
dagcomponentfuncs.myButtonCellRenderer = function(props) {
    const {setData, data} = props;
    function onClick() {
        setData();
    }
    const myStyles = { height: '30px', marginTop: '3px', marginBottom: '6px' };
    return React.createElement(
        'button',
        { onClick: onClick, className: props.className, style: myStyles },
        'Go!'
    );
};